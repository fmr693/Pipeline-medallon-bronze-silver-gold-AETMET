"""
============================================
TABLA MAESTRA DE ESTACIONES AEMET
Paso previo de la Fase 4 - Proyecto Medallón AEMET
============================================

Las observaciones de AEMET traen 'idema' (id de estación) pero NO traen la
provincia ni el nombre. Este script baja UNA VEZ el inventario de estaciones
y construye un lookup  idema → provincia, nombre, altitud  que la capa Silver
usará para enriquecer cada observación mediante un JOIN.

Flujo de la API (igual que el producer, patrón en 2 pasos):
    1. GET endpoint con api_key → devuelve URL de los datos
    2. GET a esa URL → devuelve el JSON real (en ISO-8859-15)

Salida:  s3://silver/reference/stations.parquet  (en MinIO)

Uso:  python build_stations.py
"""

import json
import logging
import os
import sys
import tempfile
import time

import duckdb
import requests
from dotenv import load_dotenv

# ============================================
# CONFIGURACIÓN
# ============================================

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# --- AEMET ---
AEMET_API_KEY = os.getenv("AEMET_API_KEY")
AEMET_BASE_URL = "https://opendata.aemet.es/opendata/api"
AEMET_ENDPOINT = "/valores/climatologicos/inventarioestaciones/todasestaciones"
REQUEST_TIMEOUT = 30
MAX_REINTENTOS = 5          # reintentos ante 429 (rate limit de AEMET)
ESPERA_DEFECTO_429 = 60     # segundos a esperar si no hay cabecera Retry-After

# --- MinIO (S3) ---
MINIO_HOST = os.getenv("MINIO_ENDPOINT", f"localhost:{os.getenv('MINIO_API_PORT', '9000')}")
MINIO_ACCESS_KEY = os.getenv("MINIO_ROOT_USER", "admin")
MINIO_SECRET_KEY = os.getenv("MINIO_ROOT_PASSWORD", "admin123")
SILVER_BUCKET = os.getenv("SILVER_BUCKET", "silver")
STATIONS_KEY = "reference/stations.parquet"
STATIONS_S3_URI = f"s3://{SILVER_BUCKET}/{STATIONS_KEY}"

# Si la tabla ya existe, por defecto se omite la descarga (idempotencia + ahorro de
# llamadas a AEMET). Poner REBUILD_STATIONS=1 para forzar su reconstrucción.
FORCE_REBUILD = os.getenv("REBUILD_STATIONS", "").lower() in ("1", "true", "yes")


# ============================================
# VALIDACIONES
# ============================================

if not AEMET_API_KEY or AEMET_API_KEY == "pon-tu-api-key-aqui":
    log.error("❌ AEMET_API_KEY no configurada en el .env")
    sys.exit(1)


# ============================================
# DESCARGA DEL INVENTARIO
# ============================================

def _get_con_reintentos(url: str, params: dict | None = None) -> requests.Response:
    """GET con reintentos y backoff ante 429 (límite de tasa de AEMET)."""
    for intento in range(1, MAX_REINTENTOS + 1):
        resp = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
        if resp.status_code != 429:
            resp.raise_for_status()
            return resp

        espera = int(resp.headers.get("Retry-After", ESPERA_DEFECTO_429))
        log.warning(
            f"⏳ 429 Too Many Requests (AEMET rate limit). "
            f"Esperando {espera}s... (intento {intento}/{MAX_REINTENTOS})"
        )
        time.sleep(espera)

    log.error("❌ Agotados los reintentos: AEMET sigue devolviendo 429.")
    log.error("   Pausa el producer un momento y reintenta (AEMET limita por API key).")
    sys.exit(1)


def descargar_inventario() -> list[dict]:
    """Descarga el inventario completo de estaciones de AEMET."""
    url = f"{AEMET_BASE_URL}{AEMET_ENDPOINT}"

    log.info("📡 Solicitando inventario de estaciones a AEMET...")
    meta = _get_con_reintentos(url, params={"api_key": AEMET_API_KEY})
    metadata = meta.json()

    if metadata.get("estado") != 200:
        log.error(f"❌ AEMET devolvió estado {metadata.get('estado')}: {metadata.get('descripcion')}")
        sys.exit(1)

    datos_url = metadata.get("datos")
    if not datos_url:
        log.error("❌ AEMET no devolvió URL de datos")
        sys.exit(1)

    log.info("📥 Descargando inventario...")
    resp = _get_con_reintentos(datos_url)

    # Los ficheros de datos de AEMET vienen en ISO-8859-15. Forzamos ese encoding:
    # la autodetección (apparent_encoding) confunde los acentos (À → Ŕ).
    estaciones = json.loads(resp.content.decode("ISO-8859-15"))

    log.info(f"✅ Recibidas {len(estaciones)} estaciones")
    return estaciones


# ============================================
# CONSTRUCCIÓN DEL LOOKUP Y ESCRITURA A MINIO
# ============================================

def configurar_s3(con: duckdb.DuckDBPyConnection) -> None:
    """Configura DuckDB (httpfs) para leer/escribir en MinIO vía S3."""
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute(f"SET s3_endpoint='{MINIO_HOST}';")
    con.execute(f"SET s3_access_key_id='{MINIO_ACCESS_KEY}';")
    con.execute(f"SET s3_secret_access_key='{MINIO_SECRET_KEY}';")
    con.execute("SET s3_use_ssl=false;")
    con.execute("SET s3_url_style='path';")
    con.execute("SET s3_region='us-east-1';")


def tabla_ya_existe() -> bool:
    """True si stations.parquet ya está en MinIO y es legible."""
    con = duckdb.connect()
    try:
        configurar_s3(con)
        con.execute(f"SELECT 1 FROM read_parquet('{STATIONS_S3_URI}') LIMIT 1")
        return True
    except Exception:
        return False
    finally:
        con.close()


def construir_y_guardar(estaciones: list[dict]) -> None:
    """Limpia el inventario y lo guarda como Parquet en MinIO."""
    # Volcamos el JSON crudo a un fichero temporal para que DuckDB lo lea
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as tmp:
        json.dump(estaciones, tmp, ensure_ascii=False)
        tmp_path = tmp.name

    con = duckdb.connect()
    try:
        configurar_s3(con)

        # 'indicativo' del inventario == 'idema' de las observaciones
        # Normalizamos nombres de provincia que AEMET reporta de dos formas
        # distintas, para que las agregaciones de Gold no se fragmenten.
        con.execute(
            f"""
            COPY (
                SELECT
                    indicativo                       AS idema,
                    nombre                           AS nombre_estacion,
                    CASE provincia
                        WHEN 'BALEARES'              THEN 'ILLES BALEARS'
                        WHEN 'STA. CRUZ DE TENERIFE' THEN 'SANTA CRUZ DE TENERIFE'
                        ELSE provincia
                    END                              AS provincia,
                    TRY_CAST(altitud AS INTEGER)     AS altitud
                FROM read_json_auto('{tmp_path.replace(os.sep, "/")}')
                WHERE indicativo IS NOT NULL
            )
            TO '{STATIONS_S3_URI}' (FORMAT PARQUET, OVERWRITE_OR_IGNORE TRUE);
            """
        )

        # Comprobación: cuántas filas y provincias quedaron
        n_filas, n_prov = con.execute(
            f"""
            SELECT COUNT(*), COUNT(DISTINCT provincia)
            FROM read_parquet('{STATIONS_S3_URI}')
            """
        ).fetchone()
        log.info(f"💾 Guardado {STATIONS_S3_URI}")
        log.info(f"   {n_filas} estaciones · {n_prov} provincias distintas")

        muestra = con.execute(
            f"SELECT idema, nombre_estacion, provincia, altitud "
            f"FROM read_parquet('{STATIONS_S3_URI}') LIMIT 5"
        ).fetchall()
        log.info("   Muestra:")
        for fila in muestra:
            log.info(f"     {fila}")
    finally:
        con.close()
        os.unlink(tmp_path)


# ============================================
# MAIN
# ============================================

def main():
    log.info("=" * 50)
    log.info("🏗️  CONSTRUCCIÓN DE TABLA MAESTRA DE ESTACIONES")
    log.info(f"   Destino: {STATIONS_S3_URI}")
    log.info("=" * 50)

    # Auto-recuperación: si ya existe, no la reconstruimos (salvo REBUILD_STATIONS=1).
    # Esto permite llamar a este script en cada ciclo del scheduler de forma barata:
    # si un 429 de AEMET impidió crearla al arranque, el siguiente ciclo lo reintenta.
    if not FORCE_REBUILD and tabla_ya_existe():
        log.info("✅ La tabla ya existe; se omite la descarga (REBUILD_STATIONS=1 para forzar).")
        return

    estaciones = descargar_inventario()
    construir_y_guardar(estaciones)

    log.info("✅ Tabla maestra lista. La Fase 4 (Silver) la usará para el JOIN.")


if __name__ == "__main__":
    main()

"""
============================================
PROCESADOR SILVER: Bronze → MinIO (Parquet) + MongoDB
Fase 4 - Proyecto Medallón AEMET
============================================

Job BATCH (no streaming). Lee el dato crudo de la capa Bronze, lo limpia y lo
deja listo para consulta:

  1. Lee todos los .jsonl de  s3://bronze/weather/...   (DuckDB)
  2. Limpia/tipa los campos meteorológicos y descarta filas sin idema/fint
  3. DEDUPLICA por (idema, fint) quedándose con la última ingesta
  4. ENRIQUECE con provincia/nombre vía JOIN con stations.parquet (build_stations.py)
  5. Escribe Parquet a  s3://silver/weather/obs_date=YYYY-MM-DD/...
  6. UPSERT del detalle limpio en MongoDB  aemet.weather_observations  (clave idema+fint)

Es idempotente: se puede reejecutar sobre todo el Bronze sin duplicar.

Uso:  python silver_processor.py
"""

import logging
import math
import os

import duckdb
from dotenv import load_dotenv
from pymongo import MongoClient, UpdateOne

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

# --- MinIO (S3) ---
MINIO_HOST = os.getenv("MINIO_ENDPOINT", f"localhost:{os.getenv('MINIO_API_PORT', '9000')}")
MINIO_ACCESS_KEY = os.getenv("MINIO_ROOT_USER", "admin")
MINIO_SECRET_KEY = os.getenv("MINIO_ROOT_PASSWORD", "admin123")
BRONZE_BUCKET = os.getenv("BRONZE_BUCKET", "bronze")
SILVER_BUCKET = os.getenv("SILVER_BUCKET", "silver")

BRONZE_GLOB = f"s3://{BRONZE_BUCKET}/weather/**/*.jsonl"
STATIONS_URI = f"s3://{SILVER_BUCKET}/reference/stations.parquet"
SILVER_OUT = f"s3://{SILVER_BUCKET}/weather"

# --- MongoDB ---
MONGO_USER = os.getenv("MONGO_ROOT_USER", "admin")
MONGO_PASS = os.getenv("MONGO_ROOT_PASSWORD", "admin123")
MONGO_PORT = os.getenv("MONGO_PORT", "27017")
MONGO_HOST = os.getenv("MONGO_HOST", "localhost")
MONGO_DB = os.getenv("MONGO_DATABASE", "aemet")
MONGO_URI = f"mongodb://{MONGO_USER}:{MONGO_PASS}@{MONGO_HOST}:{MONGO_PORT}/"
MONGO_COLLECTION = "weather_observations"


# ============================================
# DUCKDB / S3
# ============================================

def conectar_duckdb() -> duckdb.DuckDBPyConnection:
    """Conexión DuckDB configurada para leer/escribir en MinIO."""
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute(f"SET s3_endpoint='{MINIO_HOST}';")
    con.execute(f"SET s3_access_key_id='{MINIO_ACCESS_KEY}';")
    con.execute(f"SET s3_secret_access_key='{MINIO_SECRET_KEY}';")
    con.execute("SET s3_use_ssl=false;")
    con.execute("SET s3_url_style='path';")
    con.execute("SET s3_region='us-east-1';")
    return con


# SQL que limpia, deduplica y enriquece. Se reutiliza para Parquet y para Mongo.
SQL_SILVER = f"""
WITH crudo AS (
    SELECT
        idema,
        CAST(fint AS TIMESTAMP)                       AS fint,
        TRY_CAST(_metadata.ingestion_ts AS TIMESTAMP) AS ingestion_ts,
        ubi                                           AS estacion_obs,
        TRY_CAST(ta     AS DOUBLE)                    AS temperatura,
        TRY_CAST(tamin  AS DOUBLE)                    AS temp_min,
        TRY_CAST(tamax  AS DOUBLE)                    AS temp_max,
        TRY_CAST(prec   AS DOUBLE)                    AS precipitacion,
        TRY_CAST(hr     AS DOUBLE)                    AS humedad,
        TRY_CAST(pres   AS DOUBLE)                    AS presion,
        TRY_CAST(vv     AS DOUBLE)                    AS viento_vel,
        TRY_CAST(vmax   AS DOUBLE)                    AS viento_racha,
        TRY_CAST(dv     AS DOUBLE)                    AS viento_dir,
        TRY_CAST(lat    AS DOUBLE)                    AS lat,
        TRY_CAST(lon    AS DOUBLE)                    AS lon,
        TRY_CAST(alt    AS DOUBLE)                    AS altitud
    FROM read_json_auto('{BRONZE_GLOB}')
    WHERE idema IS NOT NULL AND fint IS NOT NULL
),
dedup AS (
    -- Una fila por estación y momento de observación (la última ingerida)
    SELECT * FROM crudo
    QUALIFY ROW_NUMBER() OVER (
        PARTITION BY idema, fint
        ORDER BY ingestion_ts DESC NULLS LAST
    ) = 1
)
SELECT
    d.idema,
    d.fint,
    CAST(d.fint AS DATE)          AS obs_date,
    s.nombre_estacion,
    s.provincia,
    COALESCE(s.altitud, d.altitud) AS altitud,
    d.estacion_obs,
    d.lat,
    d.lon,
    d.temperatura,
    d.temp_min,
    d.temp_max,
    d.precipitacion,
    d.humedad,
    d.presion,
    d.viento_vel,
    d.viento_racha,
    d.viento_dir
FROM dedup d
LEFT JOIN read_parquet('{STATIONS_URI}') s USING (idema)
"""


# ============================================
# ESCRITURA SILVER (PARQUET)
# ============================================

def escribir_parquet(con: duckdb.DuckDBPyConnection) -> int:
    """Escribe el dato limpio en Silver, particionado por fecha de observación."""
    con.execute(f"CREATE OR REPLACE TEMP VIEW silver_v AS {SQL_SILVER}")
    n = con.execute("SELECT COUNT(*) FROM silver_v").fetchone()[0]

    con.execute(
        f"""
        COPY (SELECT * FROM silver_v)
        TO '{SILVER_OUT}'
        (FORMAT PARQUET, PARTITION_BY (obs_date), OVERWRITE_OR_IGNORE TRUE);
        """
    )
    log.info(f"💾 Escritas {n} observaciones limpias en {SILVER_OUT}/obs_date=*/")
    return n


# ============================================
# CARGA EN MONGODB (UPSERT)
# ============================================

def _limpiar_nan(d: dict) -> dict:
    """Convierte NaN (float) en None para que Mongo no guarde NaN."""
    return {
        k: (None if isinstance(v, float) and math.isnan(v) else v)
        for k, v in d.items()
    }


def cargar_en_mongo(con: duckdb.DuckDBPyConnection) -> int:
    """Upsert del detalle limpio en MongoDB por clave (idema, fint)."""
    df = con.execute("SELECT * FROM silver_v").fetchdf()
    if df.empty:
        log.warning("⚠️  No hay datos para cargar en Mongo.")
        return 0

    cliente = MongoClient(MONGO_URI)
    col = cliente[MONGO_DB][MONGO_COLLECTION]

    # Índices: clave de upsert única + apoyos para consultas por provincia/fecha
    col.create_index([("idema", 1), ("fint", 1)], unique=True)
    col.create_index([("provincia", 1)])
    col.create_index([("fint", -1)])
    col.create_index([("provincia", 1), ("fint", -1)])

    operaciones = []
    for registro in df.to_dict("records"):
        doc = _limpiar_nan(registro)
        # obs_date es un date de pandas; lo dejamos como string ISO para Mongo
        if doc.get("obs_date") is not None:
            doc["obs_date"] = str(doc["obs_date"])
        operaciones.append(
            UpdateOne(
                {"idema": doc["idema"], "fint": doc["fint"]},
                {"$set": doc},
                upsert=True,
            )
        )

    resultado = col.bulk_write(operaciones, ordered=False)
    afectados = resultado.upserted_count + resultado.modified_count
    log.info(
        f"🍃 Mongo: {resultado.upserted_count} nuevos, "
        f"{resultado.modified_count} actualizados "
        f"(colección '{MONGO_COLLECTION}', total ops {len(operaciones)})"
    )
    cliente.close()
    return afectados


# ============================================
# MAIN
# ============================================

def main():
    log.info("=" * 50)
    log.info("🥈 PROCESADOR SILVER (Bronze → MinIO + MongoDB)")
    log.info(f"   Origen:  {BRONZE_GLOB}")
    log.info(f"   Silver:  {SILVER_OUT}")
    log.info(f"   Mongo:   {MONGO_DB}.{MONGO_COLLECTION}")
    log.info("=" * 50)

    con = conectar_duckdb()
    try:
        n_parquet = escribir_parquet(con)
        cargar_en_mongo(con)

        # Estadísticas rápidas de validación
        stats = con.execute(
            """
            SELECT
                COUNT(*)                                  AS filas,
                COUNT(DISTINCT idema)                     AS estaciones,
                COUNT(DISTINCT provincia)                 AS provincias,
                COUNT(*) FILTER (WHERE provincia IS NULL) AS sin_provincia,
                MIN(fint)                                 AS desde,
                MAX(fint)                                 AS hasta
            FROM silver_v
            """
        ).fetchone()
        log.info("📊 Resumen Silver:")
        log.info(f"   Filas: {stats[0]} · Estaciones: {stats[1]} · Provincias: {stats[2]}")
        log.info(f"   Sin provincia (sin match en inventario): {stats[3]}")
        log.info(f"   Rango temporal: {stats[4]} → {stats[5]}")
        log.info("✅ Fase 4 (Silver) completada.")
    finally:
        con.close()


if __name__ == "__main__":
    main()

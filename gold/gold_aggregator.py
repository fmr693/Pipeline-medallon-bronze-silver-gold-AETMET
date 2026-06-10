"""
============================================
AGREGADOR GOLD: Silver → MinIO (Parquet) + MongoDB
Fase 5 - Proyecto Medallón AEMET
============================================

Job BATCH. Lee la capa Silver (Parquet limpio y enriquecido) y calcula
agregaciones de negocio con GROUP BY (donde DuckDB brilla).

Métricas que produce:
  1. resumen_provincia_hora  → temp media/máx/mín, humedad, precip por provincia y hora
  2. resumen_provincia_dia   → extremos y precipitación acumulada del día por provincia
  3. ranking_estaciones      → estaciones más cálidas/frías/lluviosas por día
  4. calidad_datos           → nº estaciones reportando y huecos por hora

Cada métrica se escribe como Parquet en  s3://gold/<metrica>/obs_date=YYYY-MM-DD/...
Además, el resumen diario por provincia se vuelca a MongoDB (aemet.weather_gold)
para alimentar el dashboard de la Fase 6.

Idempotente: reejecutable sobre todo Silver.

Uso:  python gold_aggregator.py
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
SILVER_BUCKET = os.getenv("SILVER_BUCKET", "silver")
GOLD_BUCKET = os.getenv("GOLD_BUCKET", "gold")

SILVER_GLOB = f"s3://{SILVER_BUCKET}/weather/**/*.parquet"
GOLD_OUT = f"s3://{GOLD_BUCKET}"

# --- MongoDB ---
MONGO_USER = os.getenv("MONGO_ROOT_USER", "admin")
MONGO_PASS = os.getenv("MONGO_ROOT_PASSWORD", "admin123")
MONGO_PORT = os.getenv("MONGO_PORT", "27017")
MONGO_HOST = os.getenv("MONGO_HOST", "localhost")
MONGO_DB = os.getenv("MONGO_DATABASE", "aemet")
MONGO_URI = f"mongodb://{MONGO_USER}:{MONGO_PASS}@{MONGO_HOST}:{MONGO_PORT}/"
MONGO_GOLD_COLLECTION = "weather_gold"


# ============================================
# DUCKDB / S3
# ============================================

def conectar_duckdb() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute(f"SET s3_endpoint='{MINIO_HOST}';")
    con.execute(f"SET s3_access_key_id='{MINIO_ACCESS_KEY}';")
    con.execute(f"SET s3_secret_access_key='{MINIO_SECRET_KEY}';")
    con.execute("SET s3_use_ssl=false;")
    con.execute("SET s3_url_style='path';")
    con.execute("SET s3_region='us-east-1';")
    # Vista única sobre Silver que reutilizan todas las métricas
    con.execute(
        f"""
        CREATE OR REPLACE TEMP VIEW silver AS
        SELECT * FROM read_parquet('{SILVER_GLOB}', hive_partitioning=true)
        """
    )
    return con


# ============================================
# DEFINICIÓN DE LAS MÉTRICAS GOLD
# ============================================

# 1) Resumen por provincia y hora
SQL_PROVINCIA_HORA = """
SELECT
    provincia,
    obs_date,
    EXTRACT(hour FROM fint)            AS hora,
    COUNT(DISTINCT idema)             AS n_estaciones,
    ROUND(AVG(temperatura), 2)       AS temp_media,
    ROUND(MAX(temp_max), 2)          AS temp_max,
    ROUND(MIN(temp_min), 2)          AS temp_min,
    ROUND(AVG(humedad), 2)           AS humedad_media,
    ROUND(SUM(precipitacion), 2)     AS precip_total
FROM silver
WHERE provincia IS NOT NULL
GROUP BY provincia, obs_date, hora
"""

# 2) Resumen diario por provincia
SQL_PROVINCIA_DIA = """
SELECT
    provincia,
    obs_date,
    COUNT(DISTINCT idema)            AS n_estaciones,
    ROUND(AVG(temperatura), 2)      AS temp_media,
    ROUND(MAX(temp_max), 2)         AS temp_max_dia,
    ROUND(MIN(temp_min), 2)         AS temp_min_dia,
    ROUND(AVG(humedad), 2)          AS humedad_media,
    ROUND(SUM(precipitacion), 2)    AS precip_acumulada
FROM silver
WHERE provincia IS NOT NULL
GROUP BY provincia, obs_date
"""

# 3) Ranking de estaciones (por día)
SQL_RANKING_ESTACIONES = """
WITH por_estacion AS (
    SELECT
        idema, nombre_estacion, provincia, obs_date,
        ROUND(AVG(temperatura), 2)   AS temp_media,
        ROUND(MAX(temp_max), 2)      AS temp_max,
        ROUND(MIN(temp_min), 2)      AS temp_min,
        ROUND(SUM(precipitacion), 2) AS precip_total
    FROM silver
    GROUP BY idema, nombre_estacion, provincia, obs_date
)
SELECT
    *,
    RANK() OVER (PARTITION BY obs_date ORDER BY temp_max DESC)     AS rank_calor,
    RANK() OVER (PARTITION BY obs_date ORDER BY temp_min ASC)      AS rank_frio,
    RANK() OVER (PARTITION BY obs_date ORDER BY precip_total DESC) AS rank_lluvia
FROM por_estacion
"""

# 4) Calidad de dato por hora
SQL_CALIDAD_DATOS = """
SELECT
    obs_date,
    EXTRACT(hour FROM fint)                          AS hora,
    COUNT(DISTINCT idema)                            AS estaciones_reportando,
    COUNT(*)                                         AS observaciones,
    COUNT(*) FILTER (WHERE temperatura IS NULL)      AS sin_temperatura,
    COUNT(*) FILTER (WHERE precipitacion IS NULL)    AS sin_precipitacion,
    COUNT(*) FILTER (WHERE provincia IS NULL)        AS sin_provincia
FROM silver
GROUP BY obs_date, hora
"""

METRICAS = {
    "resumen_provincia_hora": SQL_PROVINCIA_HORA,
    "resumen_provincia_dia": SQL_PROVINCIA_DIA,
    "ranking_estaciones": SQL_RANKING_ESTACIONES,
    "calidad_datos": SQL_CALIDAD_DATOS,
}


# ============================================
# ESCRITURA GOLD (PARQUET)
# ============================================

def escribir_metrica(con: duckdb.DuckDBPyConnection, nombre: str, sql: str) -> int:
    """Calcula una métrica y la escribe como Parquet particionado por obs_date."""
    con.execute(f"CREATE OR REPLACE TEMP VIEW m AS {sql}")
    n = con.execute("SELECT COUNT(*) FROM m").fetchone()[0]
    con.execute(
        f"""
        COPY (SELECT * FROM m)
        TO '{GOLD_OUT}/{nombre}'
        (FORMAT PARQUET, PARTITION_BY (obs_date), OVERWRITE_OR_IGNORE TRUE);
        """
    )
    log.info(f"💾 {nombre:<24} → {n:>5} filas  ({GOLD_OUT}/{nombre}/obs_date=*/)")
    return n


# ============================================
# CARGA EN MONGODB (resumen diario por provincia)
# ============================================

def _limpiar_nan(d: dict) -> dict:
    return {
        k: (None if isinstance(v, float) and math.isnan(v) else v)
        for k, v in d.items()
    }


def cargar_gold_en_mongo(con: duckdb.DuckDBPyConnection) -> int:
    """Vuelca el resumen diario por provincia a Mongo para el dashboard."""
    df = con.execute(SQL_PROVINCIA_DIA).fetchdf()
    if df.empty:
        log.warning("⚠️  Sin datos Gold para Mongo.")
        return 0

    cliente = MongoClient(MONGO_URI)
    col = cliente[MONGO_DB][MONGO_GOLD_COLLECTION]
    col.create_index([("provincia", 1), ("obs_date", 1)], unique=True)
    col.create_index([("obs_date", -1)])

    operaciones = []
    for registro in df.to_dict("records"):
        doc = _limpiar_nan(registro)
        doc["obs_date"] = str(doc["obs_date"])
        operaciones.append(
            UpdateOne(
                {"provincia": doc["provincia"], "obs_date": doc["obs_date"]},
                {"$set": doc},
                upsert=True,
            )
        )

    res = col.bulk_write(operaciones, ordered=False)
    log.info(
        f"🍃 Mongo '{MONGO_GOLD_COLLECTION}': "
        f"{res.upserted_count} nuevos, {res.modified_count} actualizados "
        f"({len(operaciones)} provincia-día)"
    )
    cliente.close()
    return len(operaciones)


# ============================================
# MAIN
# ============================================

def main():
    log.info("=" * 50)
    log.info("🥇 AGREGADOR GOLD (Silver → MinIO + MongoDB)")
    log.info(f"   Origen: {SILVER_GLOB}")
    log.info(f"   Gold:   {GOLD_OUT}")
    log.info("=" * 50)

    con = conectar_duckdb()
    try:
        log.info("📐 Calculando métricas...")
        for nombre, sql in METRICAS.items():
            escribir_metrica(con, nombre, sql)

        cargar_gold_en_mongo(con)

        # Muestra: top 5 provincias más cálidas del último día
        log.info("🌡️  Top 5 provincias más cálidas (último día):")
        filas = con.execute(
            """
            SELECT provincia, temp_media, temp_max_dia, precip_acumulada
            FROM (%s)
            WHERE obs_date = (SELECT MAX(obs_date) FROM silver)
            ORDER BY temp_media DESC
            LIMIT 5
            """ % SQL_PROVINCIA_DIA
        ).fetchall()
        for f in filas:
            log.info(f"   {f[0]:<22} media {f[1]}°C · máx {f[2]}°C · precip {f[3]}mm")

        log.info("✅ Fase 5 (Gold) completada.")
    finally:
        con.close()


if __name__ == "__main__":
    main()

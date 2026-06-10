"""
============================================
DASHBOARD AEMET — Capa de consumo
Fase 6 - Proyecto Medallón AEMET
============================================

Visualiza el resultado del pipeline medallón leyendo de las DOS capas de servicio:
  • MongoDB  (aemet.weather_observations)  → últimas lecturas por estación ("en vivo")
  • Gold/MinIO (Parquet vía DuckDB)         → métricas agregadas (provincia/hora, rankings)

Incluye un botón para REPROCESAR el pipeline (Silver → Gold) y refrescar, de modo
que tras una nueva ingesta de AEMET puedas ver los datos actualizados.

Uso:  streamlit run app.py
"""

import os
import subprocess
import sys

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
from pymongo import MongoClient

# ============================================
# CONFIGURACIÓN
# ============================================

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(BASE_DIR, ".env"))

MINIO_HOST = os.getenv("MINIO_ENDPOINT", f"localhost:{os.getenv('MINIO_API_PORT', '9000')}")
MINIO_ACCESS_KEY = os.getenv("MINIO_ROOT_USER", "admin")
MINIO_SECRET_KEY = os.getenv("MINIO_ROOT_PASSWORD", "admin123")
GOLD_BUCKET = os.getenv("GOLD_BUCKET", "gold")

MONGO_USER = os.getenv("MONGO_ROOT_USER", "admin")
MONGO_PASS = os.getenv("MONGO_ROOT_PASSWORD", "admin123")
MONGO_PORT = os.getenv("MONGO_PORT", "27017")
MONGO_HOST = os.getenv("MONGO_HOST", "localhost")
MONGO_DB = os.getenv("MONGO_DATABASE", "aemet")
MONGO_URI = f"mongodb://{MONGO_USER}:{MONGO_PASS}@{MONGO_HOST}:{MONGO_PORT}/"

SILVER_SCRIPT = os.path.join(BASE_DIR, "silver", "silver_processor.py")
GOLD_SCRIPT = os.path.join(BASE_DIR, "gold", "gold_aggregator.py")

st.set_page_config(page_title="Medallón AEMET", page_icon="🌦️", layout="wide")


# ============================================
# ACCESO A DATOS (cacheado)
# ============================================

def _duckdb_s3() -> duckdb.DuckDBPyConnection:
    con = duckdb.connect()
    con.execute("INSTALL httpfs; LOAD httpfs;")
    con.execute(f"SET s3_endpoint='{MINIO_HOST}';")
    con.execute(f"SET s3_access_key_id='{MINIO_ACCESS_KEY}';")
    con.execute(f"SET s3_secret_access_key='{MINIO_SECRET_KEY}';")
    con.execute("SET s3_use_ssl=false;")
    con.execute("SET s3_url_style='path';")
    con.execute("SET s3_region='us-east-1';")
    return con


@st.cache_data(ttl=60, show_spinner=False)
def gold(metrica: str) -> pd.DataFrame:
    """Lee una métrica Gold (Parquet) desde MinIO."""
    uri = f"s3://{GOLD_BUCKET}/{metrica}/**/*.parquet"
    con = _duckdb_s3()
    try:
        return con.execute(
            f"SELECT * FROM read_parquet('{uri}', hive_partitioning=true)"
        ).fetchdf()
    except Exception:
        return pd.DataFrame()
    finally:
        con.close()


@st.cache_data(ttl=60, show_spinner=False)
def ultimas_lecturas() -> pd.DataFrame:
    """Última lectura por estación desde MongoDB (capa de servicio 'en vivo')."""
    cliente = MongoClient(MONGO_URI)
    col = cliente[MONGO_DB]["weather_observations"]
    campos = {
        "_id": 0, "idema": 1, "fint": 1, "lat": 1, "lon": 1, "provincia": 1,
        "nombre_estacion": 1, "temperatura": 1, "humedad": 1, "precipitacion": 1,
        "viento_vel": 1,
    }
    df = pd.DataFrame(list(col.find({}, campos)))
    cliente.close()
    if df.empty:
        return df
    # Quedarnos con la observación más reciente de cada estación
    df = df.sort_values("fint").drop_duplicates("idema", keep="last")
    return df


def reprocesar_pipeline() -> tuple[bool, str]:
    """Ejecuta Silver y luego Gold para refrescar las capas de servicio."""
    salida = []
    for etiqueta, script in [("Silver", SILVER_SCRIPT), ("Gold", GOLD_SCRIPT)]:
        res = subprocess.run(
            [sys.executable, script],
            capture_output=True, text=True, cwd=os.path.dirname(script),
        )
        salida.append(f"=== {etiqueta} ===\n{res.stdout[-1500:]}\n{res.stderr[-500:]}")
        if res.returncode != 0:
            return False, "\n".join(salida)
    return True, "\n".join(salida)


# ============================================
# CABECERA Y CONTROLES
# ============================================

st.title("🌦️ Medallón AEMET — Observación meteorológica de España")
st.caption(
    "Pipeline: AEMET → Kafka → **Bronze** (crudo) → **Silver** (limpio+enriquecido) "
    "→ **Gold** (agregado). Este panel lee de MongoDB y de la capa Gold (MinIO)."
)

col_btn1, col_btn2, _ = st.columns([1, 1, 4])
with col_btn1:
    if st.button("🔄 Refrescar vista"):
        st.cache_data.clear()
        st.rerun()
with col_btn2:
    if st.button("⚙️ Reprocesar (Silver→Gold)"):
        with st.spinner("Reprocesando Bronze → Silver → Gold..."):
            ok, log_txt = reprocesar_pipeline()
        st.cache_data.clear()
        if ok:
            st.success("Pipeline reprocesado. Datos actualizados.")
        else:
            st.error("Fallo al reprocesar. Revisa el log:")
        with st.expander("Ver log del reprocesado"):
            st.code(log_txt)

lecturas = ultimas_lecturas()
dia = gold("resumen_provincia_dia")
hora = gold("resumen_provincia_hora")
ranking = gold("ranking_estaciones")
calidad = gold("calidad_datos")

if lecturas.empty:
    st.warning(
        "No hay datos en MongoDB todavía. Asegúrate de haber ejecutado el productor, "
        "el consumidor Bronze, y luego Silver y Gold."
    )
    st.stop()

# ============================================
# KPIs
# ============================================

c1, c2, c3, c4 = st.columns(4)
c1.metric("Estaciones activas", f"{lecturas['idema'].nunique():,}")
c2.metric("Provincias", f"{lecturas['provincia'].dropna().nunique():,}")
c3.metric("Temp. media ahora", f"{lecturas['temperatura'].mean():.1f} °C")
c4.metric("Última observación", str(lecturas["fint"].max()))

st.divider()

# ============================================
# MAPA DE ÚLTIMAS TEMPERATURAS
# ============================================

st.subheader("🗺️ Última temperatura por estación")
mapa_df = lecturas.dropna(subset=["lat", "lon", "temperatura"])
fig_mapa = px.scatter_mapbox(
    mapa_df,
    lat="lat", lon="lon", color="temperatura",
    size=[8] * len(mapa_df),
    color_continuous_scale="RdYlBu_r",
    hover_name="nombre_estacion",
    hover_data={"provincia": True, "temperatura": True, "humedad": True,
                "lat": False, "lon": False},
    zoom=4.3, height=520,
)
fig_mapa.update_layout(
    mapbox_style="open-street-map",
    margin=dict(l=0, r=0, t=0, b=0),
    coloraxis_colorbar_title="°C",
)
st.plotly_chart(fig_mapa, use_container_width=True)

st.divider()

# ============================================
# AGREGADOS POR PROVINCIA (GOLD)
# ============================================

if not dia.empty:
    dias_disp = sorted(dia["obs_date"].astype(str).unique(), reverse=True)
    sel_dia = st.selectbox("📅 Día", dias_disp, index=0)
    dia_f = dia[dia["obs_date"].astype(str) == sel_dia]

    colA, colB = st.columns(2)
    with colA:
        st.subheader("🌡️ Temperatura media por provincia")
        top = dia_f.sort_values("temp_media", ascending=False)
        fig = px.bar(
            top, x="temp_media", y="provincia", orientation="h",
            color="temp_media", color_continuous_scale="RdYlBu_r",
            height=700, labels={"temp_media": "°C", "provincia": ""},
        )
        fig.update_layout(yaxis=dict(autorange="reversed"), margin=dict(t=10))
        st.plotly_chart(fig, use_container_width=True)

    with colB:
        st.subheader("🌧️ Precipitación acumulada por provincia")
        lluvia = dia_f.sort_values("precip_acumulada", ascending=False)
        fig = px.bar(
            lluvia, x="precip_acumulada", y="provincia", orientation="h",
            color="precip_acumulada", color_continuous_scale="Blues",
            height=700, labels={"precip_acumulada": "mm", "provincia": ""},
        )
        fig.update_layout(yaxis=dict(autorange="reversed"), margin=dict(t=10))
        st.plotly_chart(fig, use_container_width=True)

# ============================================
# EVOLUCIÓN HORARIA POR PROVINCIA (GOLD)
# ============================================

if not hora.empty:
    st.subheader("📈 Evolución horaria de temperatura")
    provs = sorted(hora["provincia"].dropna().unique())
    pre = [p for p in ["MADRID", "BARCELONA", "SEVILLA"] if p in provs] or provs[:3]
    sel_provs = st.multiselect("Provincias", provs, default=pre)
    if sel_provs:
        h = hora[hora["provincia"].isin(sel_provs)].copy()
        h["ts"] = h["obs_date"].astype(str) + " " + h["hora"].astype(int).astype(str).str.zfill(2) + ":00"
        h = h.sort_values("ts")
        fig = px.line(
            h, x="ts", y="temp_media", color="provincia", markers=True,
            labels={"ts": "", "temp_media": "Temp. media (°C)"}, height=400,
        )
        st.plotly_chart(fig, use_container_width=True)

st.divider()

# ============================================
# RANKINGS DE ESTACIONES (GOLD)
# ============================================

if not ranking.empty:
    st.subheader("🏆 Rankings de estaciones")
    ult_dia = ranking["obs_date"].astype(str).max()
    r = ranking[ranking["obs_date"].astype(str) == ult_dia]
    t1, t2, t3 = st.tabs(["🔥 Más cálidas", "❄️ Más frías", "🌧️ Más lluviosas"])
    cols_base = ["nombre_estacion", "provincia"]
    with t1:
        st.dataframe(
            r.nsmallest(10, "rank_calor")[cols_base + ["temp_max"]],
            use_container_width=True, hide_index=True,
        )
    with t2:
        st.dataframe(
            r.nsmallest(10, "rank_frio")[cols_base + ["temp_min"]],
            use_container_width=True, hide_index=True,
        )
    with t3:
        st.dataframe(
            r.nsmallest(10, "rank_lluvia")[cols_base + ["precip_total"]],
            use_container_width=True, hide_index=True,
        )

# ============================================
# CALIDAD DE DATO (GOLD)
# ============================================

if not calidad.empty:
    st.subheader("✅ Calidad del dato — estaciones reportando por hora")
    c = calidad.copy()
    c["ts"] = c["obs_date"].astype(str) + " " + c["hora"].astype(int).astype(str).str.zfill(2) + ":00"
    c = c.sort_values("ts")
    fig = px.bar(
        c, x="ts", y="estaciones_reportando",
        labels={"ts": "", "estaciones_reportando": "Estaciones"}, height=300,
    )
    st.plotly_chart(fig, use_container_width=True)

st.caption(
    "ℹ️ El panel refleja el último **procesado** (Silver/Gold son batch). "
    "El productor y el consumidor Bronze ingieren en continuo; pulsa "
    "**Reprocesar** para incorporar la última ingesta de AEMET."
)

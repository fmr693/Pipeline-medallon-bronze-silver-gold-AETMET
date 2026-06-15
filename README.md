# 🌦️ Medallón AEMET — Pipeline de datos meteorológicos de España

Pipeline de datos en **arquitectura Medallón** (Bronze → Silver → Gold) que ingiere
observaciones meteorológicas en tiempo real de la **API de AEMET** (Agencia Estatal de
Meteorología), las depura, las enriquece y las agrega para visualizarlas en un dashboard.

Todo el proyecto está **dockerizado**: se levanta con un único comando.

---

## 🗺️ Arquitectura

```
┌─────────────────────────────────────────────────────────────────────────┐
│                      🌍 AEMET OpenData API (fuente externa)               │
│           ~9.400 estaciones meteorológicas de España, datos crudos        │
└───────────────────────────────────┬─────────────────────────────────────┘
                                     │  cada 5 min
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  📤 PRODUCER  →  publica cada observación en Kafka                        │
└───────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  🚇 KAFKA (topic: weather-raw)  →  capa de ingesta / transporte           │
└───────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  📥 BRONZE CONSUMER  →  vuelca el JSON crudo a MinIO (sin tocarlo)        │
└───────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
        🥉 ════════════ BRONZE (MinIO bucket "bronze") ════════════
        Dato CRUDO e inmutable, fiel al origen. JSONL por fecha/hora.
                                     │   ⚙️ SCHEDULER lanza Silver→Gold cada 5 min
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  🥈 SILVER PROCESSOR                                                       │
│   1. LIMPIA    → tipa campos, parsea fechas, descarta basura             │
│   2. DEDUPLICA → de decenas de miles de duplicados a ~10.000 reales      │
│   3. ENRIQUECE → JOIN con tabla de estaciones → añade PROVINCIA y nombre │
└───────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
        🥈 ══════ SILVER (MinIO "silver" Parquet  +  MongoDB) ══════
        Dato LIMPIO + ENRIQUECIDO, una fila por estación y hora.
                                     │
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  🥇 GOLD AGGREGATOR  →  agrega con GROUP BY (medias, extremos, rankings)  │
└───────────────────────────────────┬─────────────────────────────────────┘
                                     ▼
        🥇 ═══════ GOLD (MinIO "gold" Parquet  +  MongoDB) ═══════
        Dato AGREGADO, listo para consumir (resúmenes de negocio).
                                     │
                                     ▼
┌─────────────────────────────────────────────────────────────────────────┐
│  🌦️ DASHBOARD (Streamlit)  →  http://localhost:8501                       │
│  Mapa de temperaturas, gráficas por provincia, rankings de estaciones.   │
└─────────────────────────────────────────────────────────────────────────┘
```

> **Nota de diseño:** las capas Bronze/Silver/Gold son **tiers de almacenamiento en
> el data lake (MinIO)**, que es la definición original del patrón Medallón
> (Databricks/Delta Lake). Kafka actúa como **capa de ingesta** en tiempo real, no de
> almacenamiento. El dato fluye **siempre hacia adelante**: una vez en Bronze, las
> transformaciones Bronze→Silver→Gold ocurren dentro de MinIO sin volver a Kafka.

<details>
<summary>📐 Diagrama de flujo (Mermaid — renderiza en GitHub)</summary>

```mermaid
flowchart TD
    AEMET["🌍 AEMET OpenData API<br/>~9.400 estaciones · cada 5 min"]
    PROD["📤 Producer<br/>aemet_producer.py"]
    KAFKA["🚇 Kafka<br/>topic: weather-raw<br/>(capa de INGESTA)"]
    CONS["📥 Bronze Consumer<br/>bronze_consumer.py<br/>at-least-once"]

    subgraph LAKE["🗄️ Data Lake (MinIO / S3)"]
        BRONZE["🥉 BRONZE<br/>JSONL crudo<br/>date=/hour="]
        SILVER["🥈 SILVER<br/>Parquet limpio+enriquecido<br/>obs_date="]
        GOLD["🥇 GOLD<br/>Parquet agregado<br/>4 métricas"]
    end

    MONGO[("🍃 MongoDB<br/>weather_observations<br/>weather_gold")]
    DASH["🌦️ Dashboard Streamlit<br/>:8501"]

    AEMET --> PROD --> KAFKA --> CONS --> BRONZE
    BRONZE -->|"DuckDB: limpia · dedup · JOIN provincia"| SILVER
    SILVER -->|"DuckDB: GROUP BY · rankings"| GOLD
    SILVER -.->|upsert| MONGO
    GOLD -.->|upsert| MONGO
    GOLD --> DASH
    MONGO --> DASH

    classDef bronze fill:#cd7f32,color:#fff,stroke:#8b5a2b
    classDef silver fill:#9fa8b0,color:#000,stroke:#6b7280
    classDef gold fill:#d4af37,color:#000,stroke:#a67c00
    class BRONZE bronze
    class SILVER silver
    class GOLD gold
```

</details>

---

## 🥉🥈🥇 Las capas Medallón

| Capa | Qué contiene | Formato | Dónde |
|------|--------------|---------|-------|
| 🥉 **Bronze** | Dato **crudo**, tal cual llega de AEMET (inmutable) | JSONL | MinIO `bronze` |
| 🥈 **Silver** | Dato **limpio, deduplicado y enriquecido** con provincia | Parquet | MinIO `silver` + MongoDB |
| 🥇 **Gold** | **Agregaciones** de negocio (medias, extremos, rankings) | Parquet | MinIO `gold` + MongoDB |

---

## 🧩 Componentes

| Componente | Archivo | Función |
|------------|---------|---------|
| **Producer** | `producer/aemet_producer.py` | Llama a la API de AEMET cada 5 min y publica en Kafka |
| **Bronze Consumer** | `consumer/bronze_consumer.py` | Lee de Kafka y guarda el crudo en MinIO (at-least-once) |
| **Tabla de estaciones** | `silver/build_stations.py` | Descarga el inventario AEMET → lookup `idema → provincia` |
| **Silver Processor** | `silver/silver_processor.py` | Limpia, deduplica y enriquece (DuckDB) → Silver + MongoDB |
| **Gold Aggregator** | `gold/gold_aggregator.py` | Calcula 4 métricas agregadas (DuckDB) → Gold + MongoDB |
| **Scheduler** | (en `docker-compose.yml`) | Ejecuta Silver→Gold cada `REFRESH_SECONDS` |
| **Dashboard** | `dashboard/app.py` | Visualización con Streamlit + Plotly |

### Métricas de la capa Gold
- `resumen_provincia_hora` — temperatura media/máx/mín, humedad y precipitación por provincia y hora.
- `resumen_provincia_dia` — extremos y precipitación acumulada del día por provincia.
- `ranking_estaciones` — estaciones más cálidas / frías / lluviosas por día.
- `calidad_datos` — nº de estaciones reportando y huecos por hora.

---

## 🛠️ Stack tecnológico

- **Apache Kafka** (+ Zookeeper) — ingesta y transporte en tiempo real.
- **MinIO** — data lake compatible con S3 (capas Bronze/Silver/Gold).
- **MongoDB** — base de datos de consulta rápida (capa de servicio).
- **DuckDB** — motor SQL para las transformaciones Silver/Gold sobre Parquet.
- **Streamlit + Plotly** — dashboard de visualización.
- **Docker Compose** — orquestación de todo el sistema.
- **Python 3.12**.

---

## 📁 Estructura del proyecto

```
Medallon AEMET/
├── docker-compose.yml        # Orquesta toda la infraestructura y los componentes
├── Dockerfile                # Imagen única compartida por los componentes Python
├── requirements.txt          # Dependencias combinadas
├── .env.example              # Plantilla de configuración (copiar a .env)
├── init-scripts/
│   └── mongo-init.js         # Inicializa MongoDB (colección + índices)
├── producer/
│   └── aemet_producer.py
├── consumer/
│   └── bronze_consumer.py
├── silver/
│   ├── build_stations.py
│   └── silver_processor.py
├── gold/
│   └── gold_aggregator.py
└── dashboard/
    └── app.py
```

---

## 🚀 Cómo ejecutarlo

### Requisitos
- **Docker Desktop** instalado y corriendo.
- Una **API Key de AEMET** (gratuita): https://opendata.aemet.es/centrodedescargas/altaUsuario

### Pasos

1. **Clona el repositorio** y entra en la carpeta.

2. **Configura las credenciales**: copia la plantilla y pon tu API Key de AEMET.
   ```bash
   cp .env.example .env
   # edita .env y rellena AEMET_API_KEY
   ```

3. **Levanta todo**:
   ```bash
   docker compose up -d --build
   ```

4. **Abre el dashboard**: http://localhost:8501

> El primer ciclo de datos puede tardar unos minutos (el `scheduler` espera a que haya
> datos en Bronze y respeta el límite de peticiones de AEMET).

### Parar el sistema
```bash
docker compose down          # para los contenedores (los datos persisten en volúmenes)
docker compose down -v       # para y BORRA también los datos
```

---

## 🔌 Interfaces web

| Servicio | URL | Qué muestra | Credenciales |
|----------|-----|-------------|--------------|
| 🌦️ **Dashboard** | http://localhost:8501 | Mapa, gráficas y rankings (producto final) | — |
| 📊 **Kafka UI** | http://localhost:8080 | Mensajes fluyendo por el topic `weather-raw` | — |
| 🗄️ **MinIO** | http://localhost:9001 | Data lake: buckets `bronze`/`silver`/`gold` | `admin` / `admin123` |
| 🍃 **Mongo Express** | http://localhost:8081 | Colecciones `weather_observations` y `weather_gold` | `admin` / `admin123` |

---

## ⚙️ Configuración (`.env`)

| Variable | Descripción | Por defecto |
|----------|-------------|-------------|
| `AEMET_API_KEY` | Tu clave de la API de AEMET (**obligatoria**) | — |
| `KAFKA_TOPIC` | Nombre del topic de ingesta | `weather-raw` |
| `REFRESH_SECONDS` | Intervalo del scheduler Silver→Gold | `300` |
| `DASHBOARD_PORT` | Puerto del dashboard | `8501` |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | Credenciales de MinIO | `admin` / `admin123` |
| `MONGO_ROOT_USER` / `MONGO_ROOT_PASSWORD` | Credenciales de MongoDB | `admin` / `admin123` |

> ⚠️ El archivo `.env` contiene secretos y **no se sube al repositorio** (está en
> `.gitignore`). Usa `.env.example` como plantilla.

---

## 🎓 Material de defensa

En [`docs/`](docs/) están los materiales para la presentación en clase:

- [`docs/DEFENSA.md`](docs/DEFENSA.md) — diapositivas (formato **Marp**, exportables a PDF/PPTX).
- [`docs/GUION.md`](docs/GUION.md) — guion slide a slide + **banco de preguntas** del tribunal.

Exportar las diapositivas a PDF:
```bash
npx @marp-team/marp-cli docs/DEFENSA.md --pdf
# o instalar la extensión "Marp for VS Code" → "Export slide deck"
```

---

## 📝 Licencia

Proyecto educativo. Datos meteorológicos: © AEMET.

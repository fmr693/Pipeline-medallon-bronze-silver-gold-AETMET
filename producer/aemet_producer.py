"""
============================================
PRODUCTOR AEMET → KAFKA
Fase 2 - Proyecto Medallón AEMET
============================================

Este script:
1. Se conecta a la API de AEMET OpenData
2. Obtiene observaciones meteorológicas cada 5 min
3. Publica cada observación en el topic 'weather-raw' de Kafka

Usa confluent-kafka (librería oficial de Confluent) compatible con Python 3.13+

Uso:  python aemet_producer.py
"""

import json
import logging
import os
import sys
import time
from datetime import datetime, timezone

import requests
from confluent_kafka import Producer
from dotenv import load_dotenv

# ============================================
# CONFIGURACIÓN
# ============================================

# Cargar variables del .env (busca en la raíz del proyecto)
load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))

# --- Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# --- Constantes ---
AEMET_API_KEY = os.getenv("AEMET_API_KEY")
AEMET_BASE_URL = "https://opendata.aemet.es/opendata/api"
AEMET_ENDPOINT = "/observacion/convencional/todas"

KAFKA_BROKER = os.getenv(
    "KAFKA_BOOTSTRAP_SERVERS", f"localhost:{os.getenv('KAFKA_PORT', '29092')}"
)
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "weather-raw")

POLL_INTERVAL_SECONDS = 300  # 5 minutos
REQUEST_TIMEOUT = 30


# ============================================
# VALIDACIONES INICIALES
# ============================================

if not AEMET_API_KEY or AEMET_API_KEY == "pon-tu-api-key-aqui":
    log.error("❌ AEMET_API_KEY no configurada en el .env")
    log.error("   Edita el archivo .env y pon tu clave real de AEMET")
    sys.exit(1)

log.info("🔑 API Key de AEMET detectada")


# ============================================
# CALLBACK DE ENTREGA KAFKA
# ============================================

def delivery_callback(err, msg):
    """Callback tras cada mensaje enviado a Kafka."""
    if err:
        log.error(f"  ❌ Error al entregar mensaje: {err}")
    else:
        log.debug(
            f"  📤 Entregado: {msg.key().decode('utf-8') if msg.key() else '?'} "
            f"→ partición {msg.partition()}, offset {msg.offset()}"
        )


# ============================================
# FUNCIONES PRINCIPALES
# ============================================

def obtener_datos_aemet() -> list[dict] | None:
    """
    Obtiene los datos de observación de AEMET.

    Flujo de la API:
      1. GET con API Key → devuelve URL de los datos
      2. GET a la URL de datos → devuelve el JSON real

    Returns:
        Lista de observaciones, o None si hay error.
    """
    url = f"{AEMET_BASE_URL}{AEMET_ENDPOINT}"

    try:
        log.info("📡 Solicitando datos a AEMET...")
        respuesta = requests.get(
            url,
            params={"api_key": AEMET_API_KEY},
            timeout=REQUEST_TIMEOUT,
        )
        respuesta.raise_for_status()
        metadata = respuesta.json()

        if metadata.get("estado") != 200:
            log.error(f"❌ AEMET devolvió estado {metadata.get('estado')}: {metadata.get('descripcion')}")
            return None

        datos_url = metadata.get("datos")
        if not datos_url:
            log.error("❌ AEMET no devolvió URL de datos")
            return None

        log.info("📥 Descargando datos...")
        respuesta_datos = requests.get(datos_url, timeout=REQUEST_TIMEOUT)
        respuesta_datos.raise_for_status()
        observaciones = respuesta_datos.json()

        log.info(f"✅ Recibidas {len(observaciones)} observaciones de AEMET")
        return observaciones

    except requests.exceptions.Timeout:
        log.error("❌ Timeout al conectar con AEMET")
        return None
    except requests.exceptions.ConnectionError:
        log.error("❌ Error de conexión con AEMET. ¿Hay internet?")
        return None
    except requests.exceptions.RequestException as e:
        log.error(f"❌ Error HTTP: {e}")
        return None
    except json.JSONDecodeError as e:
        log.error(f"❌ Error decodificando JSON: {e}")
        return None


def crear_productor_kafka() -> Producer:
    """
    Crea y devuelve un productor de Kafka usando confluent-kafka.

    Returns:
        Instancia de Producer lista para enviar mensajes.
    """
    config = {
        "bootstrap.servers": KAFKA_BROKER,
        "acks": "all",
        "retries": 3,
        "max.in.flight.requests.per.connection": 1,
        "client.id": "aemet-producer",
    }

    log.info(f"🔌 Conectando a Kafka en {KAFKA_BROKER}...")
    producer = Producer(config)

    # Probar conexión obteniendo metadatos del clúster
    try:
        metadata = producer.list_topics(timeout=10)
        log.info(f"✅ Conectado a Kafka. Topics: {len(metadata.topics)}")
        if KAFKA_TOPIC in metadata.topics:
            log.info(f"   Topic '{KAFKA_TOPIC}' encontrado ✅")
        else:
            log.warning(f"   ⚠️  Topic '{KAFKA_TOPIC}' no encontrado.")
    except Exception as e:
        log.error(f"❌ No se pudo conectar a Kafka: {e}")
        log.error("   ¿Está Docker corriendo? Ejecuta: docker compose up -d")
        raise

    return producer


def enriquecer_observacion(obs: dict) -> dict:
    """Añade metadatos de trazabilidad a la observación."""
    obs["_metadata"] = {
        "fuente": "AEMET OpenData",
        "ingestion_ts": datetime.now(timezone.utc).isoformat(),
        "pipeline": "medallon-aemet",
        "capa": "bronze",
    }
    return obs


def publicar_en_kafka(producer: Producer, topic: str, observaciones: list[dict]) -> int:
    """Publica las observaciones en Kafka, una por mensaje."""
    publicados = 0
    for obs in observaciones:
        try:
            observacion_enriquecida = enriquecer_observacion(obs)
            clave = obs.get("idema", "desconocida")
            valor_json = json.dumps(observacion_enriquecida, ensure_ascii=False)

            producer.produce(
                topic=topic,
                key=clave,
                value=valor_json.encode("utf-8"),
                callback=delivery_callback,
            )
            publicados += 1

        except Exception as e:
            log.error(f"  ❌ Error en {obs.get('idema', '?')}: {e}")

    # Forzar envío de todos los mensajes pendientes
    producer.flush(timeout=30)
    return publicados


# ============================================
# BUCLE PRINCIPAL
# ============================================

def main():
    """Bucle infinito: obtener datos → publicar en Kafka → esperar → repetir."""
    log.info("=" * 50)
    log.info("🚀 PRODUCTOR AEMET → KAFKA INICIADO")
    log.info(f"   Topic: {KAFKA_TOPIC}")
    log.info(f"   Broker: {KAFKA_BROKER}")
    log.info(f"   Intervalo: {POLL_INTERVAL_SECONDS}s ({POLL_INTERVAL_SECONDS // 60} min)")
    log.info(f"   Endpoint: {AEMET_ENDPOINT}")
    log.info("=" * 50)

    # Conectar a Kafka
    try:
        producer = crear_productor_kafka()
    except Exception:
        sys.exit(1)

    ciclo = 0

    try:
        while True:
            ciclo += 1
            log.info(f"\n🔄 Ciclo #{ciclo} — {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

            # 1. Obtener datos
            observaciones = obtener_datos_aemet()

            if observaciones is None:
                log.warning("⚠️  No se obtuvieron datos. Reintentando en el próximo ciclo...")
            elif len(observaciones) == 0:
                log.warning("⚠️  AEMET devolvió 0 observaciones.")
            else:
                # 2. Publicar en Kafka
                publicados = publicar_en_kafka(producer, KAFKA_TOPIC, observaciones)
                log.info(f"📊 Publicadas {publicados}/{len(observaciones)} observaciones en Kafka")

            # 3. Esperar
            log.info(f"⏳ Esperando {POLL_INTERVAL_SECONDS // 60} minutos...")
            time.sleep(POLL_INTERVAL_SECONDS)

    except KeyboardInterrupt:
        log.info("\n🛑 Productor detenido por el usuario (Ctrl+C)")
    finally:
        log.info("🔌 Cerrando conexión con Kafka...")
        producer.flush(timeout=10)
        log.info("👋 ¡Hasta luego!")


if __name__ == "__main__":
    main()


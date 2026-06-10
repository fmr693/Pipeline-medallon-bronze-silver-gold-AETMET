"""
============================================
CONSUMIDOR BRONZE: KAFKA → MinIO
Fase 3 - Proyecto Medallón AEMET
============================================

Este script:
1. Consume las observaciones del topic 'weather-raw' de Kafka
2. Las acumula en micro-lotes
3. Vuelca el dato CRUDO TAL CUAL en MinIO (bucket 'bronze') en formato JSONL,
   particionado por fecha/hora de ingesta
4. Confirma los offsets SOLO tras una escritura exitosa (semántica at-least-once)

Capa Bronze = dato inmutable y fiel al origen. NO se transforma nada aquí.

Particionado en MinIO:
    bronze/weather/date=YYYY-MM-DD/hour=HH/batch_<timestamp>_<n>.jsonl

Uso:  python bronze_consumer.py
"""

import io
import json
import logging
import os
import signal
import sys
import time
from datetime import datetime, timezone

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError
from confluent_kafka import Consumer, KafkaError, KafkaException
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

# --- Kafka ---
KAFKA_BROKER = os.getenv(
    "KAFKA_BOOTSTRAP_SERVERS", f"localhost:{os.getenv('KAFKA_PORT', '29092')}"
)
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "weather-raw")
CONSUMER_GROUP = os.getenv("BRONZE_CONSUMER_GROUP", "bronze-consumer")

# --- MinIO (S3) ---
MINIO_HOST = os.getenv("MINIO_ENDPOINT", f"localhost:{os.getenv('MINIO_API_PORT', '9000')}")
MINIO_URL = f"http://{MINIO_HOST}"
MINIO_ACCESS_KEY = os.getenv("MINIO_ROOT_USER", "admin")
MINIO_SECRET_KEY = os.getenv("MINIO_ROOT_PASSWORD", "admin123")
BRONZE_BUCKET = os.getenv("BRONZE_BUCKET", "bronze")

# --- Lotes ---
BATCH_MAX_MESSAGES = int(os.getenv("BRONZE_BATCH_MAX_MESSAGES", "2000"))
BATCH_MAX_SECONDS = int(os.getenv("BRONZE_BATCH_MAX_SECONDS", "30"))
POLL_TIMEOUT = 1.0  # segundos que espera cada poll()


# ============================================
# PARADA LIMPIA (Ctrl+C / docker stop)
# ============================================

_corriendo = True


def _manejar_parada(signum, frame):
    global _corriendo
    log.info("🛑 Señal de parada recibida. Cerrando tras vaciar el lote actual...")
    _corriendo = False


signal.signal(signal.SIGINT, _manejar_parada)
signal.signal(signal.SIGTERM, _manejar_parada)


# ============================================
# CLIENTES
# ============================================

def crear_cliente_minio():
    """Crea el cliente S3 apuntando a MinIO y garantiza que el bucket existe."""
    log.info(f"🔌 Conectando a MinIO en {MINIO_URL}...")
    s3 = boto3.client(
        "s3",
        endpoint_url=MINIO_URL,
        aws_access_key_id=MINIO_ACCESS_KEY,
        aws_secret_access_key=MINIO_SECRET_KEY,
        config=Config(signature_version="s3v4"),
        region_name="us-east-1",
    )

    # Verificar/crear el bucket bronze
    try:
        s3.head_bucket(Bucket=BRONZE_BUCKET)
        log.info(f"✅ Bucket '{BRONZE_BUCKET}' encontrado")
    except ClientError:
        log.warning(f"⚠️  Bucket '{BRONZE_BUCKET}' no existe. Creándolo...")
        s3.create_bucket(Bucket=BRONZE_BUCKET)
        log.info(f"✅ Bucket '{BRONZE_BUCKET}' creado")

    return s3


def crear_consumidor_kafka() -> Consumer:
    """Crea el consumidor de Kafka con commit manual de offsets."""
    config = {
        "bootstrap.servers": KAFKA_BROKER,
        "group.id": CONSUMER_GROUP,
        "auto.offset.reset": "earliest",   # empezar desde el principio si no hay offset
        "enable.auto.commit": False,        # confirmamos a mano tras escribir en MinIO
        "client.id": "bronze-consumer",
    }

    log.info(f"🔌 Conectando a Kafka en {KAFKA_BROKER}...")
    consumer = Consumer(config)
    consumer.subscribe([KAFKA_TOPIC])
    log.info(f"✅ Suscrito al topic '{KAFKA_TOPIC}' (grupo: {CONSUMER_GROUP})")
    return consumer


# ============================================
# ESCRITURA EN BRONZE
# ============================================

def construir_clave_objeto(n_mensajes: int) -> str:
    """
    Genera la ruta del objeto en MinIO particionada por fecha/hora de ingesta.

    Ej: weather/date=2026-06-10/hour=14/batch_20260610T142233456Z_2000.jsonl
    """
    ahora = datetime.now(timezone.utc)
    fecha = ahora.strftime("%Y-%m-%d")
    hora = ahora.strftime("%H")
    sello = ahora.strftime("%Y%m%dT%H%M%S%f")[:-3] + "Z"
    return f"weather/date={fecha}/hour={hora}/batch_{sello}_{n_mensajes}.jsonl"


def volcar_lote(s3, lote: list[bytes]) -> bool:
    """
    Escribe el lote como un único objeto JSONL en MinIO.

    Cada mensaje se escribe TAL CUAL llegó de Kafka (una observación por línea).
    Devuelve True si la subida fue correcta.
    """
    if not lote:
        return True

    buffer = io.BytesIO()
    for valor in lote:
        buffer.write(valor)
        buffer.write(b"\n")
    buffer.seek(0)

    clave = construir_clave_objeto(len(lote))

    try:
        s3.put_object(
            Bucket=BRONZE_BUCKET,
            Key=clave,
            Body=buffer.getvalue(),
            ContentType="application/x-ndjson",
        )
        log.info(f"💾 Escrito s3://{BRONZE_BUCKET}/{clave}  ({len(lote)} obs.)")
        return True
    except ClientError as e:
        log.error(f"❌ Error escribiendo en MinIO: {e}")
        return False


# ============================================
# BUCLE PRINCIPAL
# ============================================

def main():
    log.info("=" * 50)
    log.info("🚀 CONSUMIDOR BRONZE (Kafka → MinIO) INICIADO")
    log.info(f"   Topic:   {KAFKA_TOPIC}")
    log.info(f"   Broker:  {KAFKA_BROKER}")
    log.info(f"   Bucket:  {BRONZE_BUCKET}")
    log.info(f"   Lote:    máx {BATCH_MAX_MESSAGES} msg ó {BATCH_MAX_SECONDS}s")
    log.info("=" * 50)

    s3 = crear_cliente_minio()
    consumer = crear_consumidor_kafka()

    lote: list[bytes] = []
    inicio_lote = time.monotonic()
    total_volcado = 0

    def _flush() -> bool:
        """Vuelca el lote y confirma offsets. Devuelve False si falla la escritura."""
        nonlocal lote, inicio_lote, total_volcado
        if not lote:
            inicio_lote = time.monotonic()
            return True
        if volcar_lote(s3, lote):
            consumer.commit(asynchronous=False)  # commit solo tras escritura OK
            total_volcado += len(lote)
            log.info(f"   ✅ Offsets confirmados. Total acumulado: {total_volcado}")
            lote = []
            inicio_lote = time.monotonic()
            return True
        # Si falla la escritura NO confirmamos: se reprocesará el lote
        log.error("   ⚠️  No se confirman offsets; el lote se reintentará.")
        return False

    try:
        while _corriendo:
            msg = consumer.poll(POLL_TIMEOUT)

            # ¿Toca vaciar por tiempo aunque no haya mensaje nuevo?
            if msg is None:
                if lote and (time.monotonic() - inicio_lote) >= BATCH_MAX_SECONDS:
                    if not _flush():
                        time.sleep(2)  # respiro antes de reintentar
                continue

            if msg.error():
                if msg.error().code() == KafkaError._PARTITION_EOF:
                    continue  # fin de partición: normal
                raise KafkaException(msg.error())

            # Mensaje válido: lo añadimos al lote tal cual (bytes crudos)
            lote.append(msg.value())

            # ¿Vaciar por tamaño o por tiempo?
            por_tamano = len(lote) >= BATCH_MAX_MESSAGES
            por_tiempo = (time.monotonic() - inicio_lote) >= BATCH_MAX_SECONDS
            if por_tamano or por_tiempo:
                if not _flush():
                    time.sleep(2)

    except KafkaException as e:
        log.error(f"❌ Error de Kafka: {e}")
    finally:
        log.info("🔻 Vaciando lote final antes de cerrar...")
        _flush()
        consumer.close()
        log.info(f"👋 Consumidor cerrado. Total observaciones volcadas: {total_volcado}")


if __name__ == "__main__":
    main()

# ============================================
# Imagen única compartida por todos los componentes Python
# (producer, consumer Bronze, jobs Silver/Gold, scheduler, dashboard).
# Cada servicio del docker-compose usa esta misma imagen con un 'command' distinto.
# ============================================
FROM python:3.12-slim

WORKDIR /app

# Dependencias Python (capa cacheable: solo se reinstala si cambia requirements.txt)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-instalar la extensión httpfs de DuckDB (acceso S3/MinIO) dentro de la imagen,
# para no depender de descargarla en tiempo de ejecución.
RUN python -c "import duckdb; duckdb.connect().execute('INSTALL httpfs')"

# Código de los componentes
COPY producer  ./producer
COPY consumer  ./consumer
COPY silver    ./silver
COPY gold      ./gold
COPY dashboard ./dashboard

# La configuración llega por variables de entorno (env_file + environment en compose).
# NO copiamos el .env a la imagen (contiene secretos).

CMD ["python", "--version"]

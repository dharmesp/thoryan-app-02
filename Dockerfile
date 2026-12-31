# AmpMiner backend: FastAPI serving public/ and /api. Telemetry lives in Supabase; settings saved from
# the Settings pages and the profile-upload history live on the volume at DATA_DIR (see fly.toml).
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=8080

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY backend/ backend/
COPY public/ public/

# The app runs as a non-root user; the entrypoint starts as root only to chown the volume.
RUN useradd --create-home --uid 10001 app
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

EXPOSE 8080
ENTRYPOINT ["sh", "/usr/local/bin/docker-entrypoint.sh"]
CMD ["python", "-m", "backend"]

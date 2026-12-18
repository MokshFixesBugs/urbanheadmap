# Unified multi-stage production Dockerfile for single-service full-stack deployment (Railway)

FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FRONTEND_DIST_DIR=/app/static \
    CACHE_DB_PATH=/app/data/uhi_cache.db \
    DATA_MODE=auto \
    BROWSER_KEYS_ENABLED=true \
    API_KEYS_UI_ENABLED=true \
    API_KEYS_ALLOW_REMOTE=false \
    RATE_LIMIT_ENABLED=true \
    LOG_LEVEL=INFO \
    PORT=8080

RUN useradd --create-home --shell /bin/bash appuser

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/app.py ./app.py
COPY --from=frontend-builder /frontend/dist ./static

RUN mkdir -p /app/data && chown -R appuser:appuser /app
USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import json, os, urllib.request; port=os.environ.get('PORT','8080'); d=json.load(urllib.request.urlopen(f'http://127.0.0.1:{port}/api/health')); assert d.get('status')=='ok'" || exit 1

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --workers 1 --proxy-headers --forwarded-allow-ips '*'"]

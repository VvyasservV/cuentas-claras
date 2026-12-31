# Un solo contenedor: FastAPI sirve la API y el frontend ya compilado.

# 1) Frontend
FROM node:22-alpine AS frontend
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# 2) Backend
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FRONTEND_DIR=/app/frontend/dist \
    UV_PROJECT_ENVIRONMENT=/opt/venv UV_PYTHON_DOWNLOADS=never PATH=/opt/venv/bin:$PATH
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
# Las versiones exactas salen de uv.lock (la app no se instala como paquete).
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0,source=/uv,target=/bin/uv \
    uv sync --frozen --no-dev --no-cache
COPY backend/ ./
COPY --from=frontend /app/frontend/dist /app/frontend/dist
RUN useradd --create-home cuentas && chown -R cuentas /app/backend
USER cuentas
EXPOSE 8000
# De quién se acepta X-Forwarded-For: solo de la red interna del proveedor, no de cualquiera.
ENV FORWARDED_ALLOW_IPS=127.0.0.1,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16
ENV REGISTROS=json
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request as u; u.urlopen(f\"http://127.0.0.1:{os.environ.get('PORT', 8000)}/api/salud\", timeout=4)"]
CMD ["sh", "arrancar.sh"]

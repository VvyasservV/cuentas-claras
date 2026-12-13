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
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 FRONTEND_DIR=/app/frontend/dist
WORKDIR /app/backend
COPY backend/pyproject.toml ./
# Solo las dependencias del pyproject (la app no se instala como paquete).
RUN python -c "import tomllib; print('\n'.join(tomllib.load(open('pyproject.toml','rb'))['project']['dependencies']))" > /tmp/req.txt \
 && pip install --no-cache-dir -r /tmp/req.txt
COPY backend/ ./
COPY --from=frontend /app/frontend/dist /app/frontend/dist
RUN useradd --create-home cuentas && chown -R cuentas /app/backend
USER cuentas
EXPOSE 8000
# Migraciones y datos de demo (la semilla no hace nada si ya existen) antes de arrancar.
CMD ["sh", "-c", "alembic upgrade head && python semilla.py && uvicorn --factory app.main:crear_app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]

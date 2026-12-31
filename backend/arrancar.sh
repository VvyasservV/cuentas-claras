#!/bin/sh
# Arranque de la imagen. Con MIGRAR_AL_ARRANCAR=0 las migraciones se corren antes, como paso del
# despliegue: alembic upgrade head
set -e
if [ "${MIGRAR_AL_ARRANCAR:-1}" = "1" ]; then
  alembic upgrade head
fi
python semilla.py # solo crea datos con DEMO=1
exec uvicorn --factory app.main:crear_app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers --timeout-graceful-shutdown 5

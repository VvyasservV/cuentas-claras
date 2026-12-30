# Cuentas Claras

Menú digital por QR para restaurantes: los comensales de una mesa piden juntos, la cocina recibe las rondas al instante y cada quien paga su parte con CoDi desde su celular.

Estado: en construcción. La propuesta completa (modelo del dinero, esquema, API y fases) está en el documento de diseño del proyecto.

## Desarrollo local

Necesitas [uv](https://docs.astral.sh/uv/), Node 22 y un Postgres 16.

```bash
cd backend
uv sync --extra dev        # instala las versiones exactas de uv.lock
export DATABASE_URL=postgresql://postgres@localhost:5432/cuentas SECRET_KEY=$(uv run python -c "import secrets; print(secrets.token_urlsafe(48))") COOKIES_SEGURAS=0 PEY_MODO=simulado
uv run alembic upgrade head
uv run python semilla.py   # restaurante de demo, imprime los accesos
uv run uvicorn app.main:crear_app --factory --reload
```

Con `PEY_MODO=simulado` los cobros no salen a pey ni piden una llave.

### Pruebas

Las pruebas borran las tablas de la base que usan, así que necesitan una propia. Por omisión es
`postgresql://postgres@localhost:5433/cuentas_test`; se cambia con `TEST_DATABASE_URL`.

```bash
docker run -d --rm --name cuentas-test -p 5433:5432 -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=cuentas_test postgres:16-alpine
cd backend
DATABASE_URL=postgresql://postgres@localhost:5433/cuentas_test uv run alembic upgrade head
uv run python -m pytest -q
uv run ruff check .
```

GitHub Actions corre lo mismo en cada PR, junto con las pruebas del frontend, las auditorías de
dependencias y el arranque de la imagen.

### Frontend

```bash
cd frontend
npm ci
npm run dev      # http://localhost:5173, manda /api al backend en :8000
npm test         # pruebas del codificador ESC/POS
```

- Comensal: `/mesa/<qr_token>` (celular).
- Negocio: `/negocio` (mesero, cocina y panel del dueño).

La marca de cada restaurante (colores, letra, forma, textos, propinas, logo) se edita en
**Panel → Marca** y llega a los celulares al instante. Las impresoras térmicas ESC/POS de 58 u
80 mm se conectan desde **Panel → Impresora** por USB, Bluetooth/serie o el diálogo de impresión.

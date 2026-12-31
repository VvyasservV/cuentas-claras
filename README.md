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
DEMO=1 uv run python semilla.py   # restaurante de demo, imprime los accesos
uv run uvicorn app.main:crear_app --factory --reload
```

Con `PEY_MODO=simulado` los cobros no salen a pey ni piden una llave.

### Primer restaurante

Fuera de la demo, el restaurante y su dueño se crean a mano. La contraseña se pide en la terminal y
no se muestra:

```bash
cd backend
uv run python crear_dueno.py
```

El dueño da de alta a su equipo en **Panel → Personal** y decide en **Panel → Acceso** quién abre
las mesas, si se pide un código para unirse y a partir de cuántos platillos el pedido pasa por el
mesero. Un restaurante nuevo empieza con el mesero autorizando cada mesa.

## Configuración

| Variable | Para qué sirve |
|---|---|
| `DATABASE_URL` | Conexión a Postgres. |
| `SECRET_KEY` | Firma las sesiones. Cambiarla cierra todas. |
| `FERNET_KEYS` | Llaves que cifran las credenciales de pey, separadas por comas. La primera cifra y todas descifran. `FERNET_KEY` sigue funcionando con una sola. |
| `COOKIES_SEGURAS` | `1` por omisión: cookies solo por https, HSTS y sin documentación pública de la API. `0` solo en desarrollo. |
| `CABECERA_IP` | Cabecera donde el proxy pone la IP del visitante, por ejemplo `CF-Connecting-IP`. Úsala solo si todas las peticiones pasan por ese proxy. |
| `TIEMPO_REAL` | `avisos` (por defecto): Postgres avisa a las pantallas en cuanto algo cambia. Usa `sondeo` si la base está detrás de un pooler como pgbouncer; las pantallas preguntan cada segundo. |
| `FORWARDED_ALLOW_IPS` | De qué redes se acepta `X-Forwarded-For`. La imagen trae las privadas. |
| `DEMO` | `1` crea el restaurante de demo. En un servidor también pide `DEMO_CLAVE_DUENO`, `DEMO_CLAVE_MESERO` y `DEMO_CLAVE_COCINA`. |

### Cambiar la llave de cifrado

1. Pon `FERNET_KEYS=nueva,anterior` y reinicia. La app cifra con la nueva y lee las dos.
2. Corre `uv run python recifrar.py` en `backend`.
3. Deja `FERNET_KEYS=nueva` y reinicia. Guarda la anterior mientras conserves respaldos hechos con ella.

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
npm test         # pruebas de la interfaz
npm run build && npm run presupuesto   # el JS del comensal no pasa de 90 kB
```

Las de navegador recorren la app completa a 375 px y revisan accesibilidad con axe. Necesitan la app corriendo con `DEMO=1`, `PEY_MODO=simulado` y `COOKIES_SEGURAS=0`:

```bash
npx playwright install chromium
E2E_URL=http://127.0.0.1:8000 DEMO_CLAVE_DUENO=... npm run e2e
```

- Comensal: `/mesa/<qr_token>` (celular).
- Negocio: `/negocio` (mesero, cocina y panel del dueño).

El dueño puede encender **Panel → Pagos → Mandar el cobro al banco del cliente**: quien paga recibe
una notificación en su app del banco y no necesita otro teléfono para escanear. Viene apagado; antes
de encenderlo conviene hacer un cobro de $1 con un banco real. El número de celular no se guarda.
Con `PEY_MODO=simulado` la pantalla de pago trae un botón para simular que el banco confirmó.

La marca de cada restaurante (colores, letra, forma, textos, propinas, logo) se edita en
**Panel → Marca** y llega a los celulares al instante. Las impresoras térmicas ESC/POS de 58 u
80 mm se conectan desde **Panel → Impresora** por USB, Bluetooth/serie o el diálogo de impresión.

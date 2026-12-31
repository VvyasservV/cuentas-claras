# Cuentas Claras

Al final de la comida, la mesa espera la cuenta, hace cuentas y espera la terminal. Aquí cada quien escanea el QR de la mesa, pide desde su celular y paga su parte con CoDi, transferencia, efectivo, tarjeta o Apple Pay y Google Pay. La cocina, el mesero y el dueño ven lo mismo en el momento.

![Ana y Beto piden, dividen la cuenta y pagan cada quien desde su celular; el mesero ve la mesa pagada](docs/recorrido.gif)

## Pruébalo

Con Docker, desde la carpeta del repositorio:

```bash
docker compose up --build
```

En tu equipo no se cobra de verdad ni necesitas cuenta de pey. Publicada, la app usa cobros reales.

| Quién | Dónde | Entrar |
|---|---|---|
| Comensal | <http://localhost:8000/mesa/demo-1> | Escribe tu nombre |
| Mesero, cocina y dueño | <http://localhost:8000/negocio> | `mesero@demo.local`, `cocina@demo.local` o `dueno@demo.local`, con la contraseña `demo-local` |

Abre la mesa en dos ventanas, una privada, para ser dos comensales. Para recorrer un pago completo elige efectivo y confírmalo como mesero. `docker compose down -v` borra todo. Si el puerto 8000 está ocupado: `PUERTO=8001 docker compose up --build`.

## Cómo funciona

```mermaid
flowchart LR
    CO[Comensal<br/>React] -->|HTTP y SSE| API[FastAPI]
    ME[Mesero, cocina y dueño<br/>React] -->|HTTP y SSE| API
    ME -->|USB o serie| IM[Impresora ESC/POS]
    API -->|Pedido, pago y evento en la misma transacción| DB[(PostgreSQL)]
    DB -->|NOTIFY: hay algo nuevo| API
    API -->|Crea cobros y consulta transacciones| PEY[pey / CoDi]
    PEY -->|Webhook firmado| API
    BA[Barrido cada 60 s<br/>mismo proceso] -->|Cobros vencidos| DB
    BA -->|Pregunta antes de darlos por vencidos| PEY
```

El dinero va directo a la cuenta del restaurante en pey. La app no lo recibe ni lo retiene.

Las decisiones que más pesan, con lo que cuesta cada una:

1. [El dinero se guarda en centavos enteros](docs/decisiones/0001-centavos-enteros.md)
2. [Reservar, llamar al proveedor y confirmar por separado](docs/decisiones/0002-reservar-llamar-confirmar.md)
3. [Un pago que llega tarde se registra](docs/decisiones/0003-el-pago-tardio-se-registra.md)
4. [Tiempo real con SSE y Postgres](docs/decisiones/0004-tiempo-real-sobre-postgres.md)
5. [Las reglas del dinero también están en la base](docs/decisiones/0005-reglas-del-dinero-en-la-base.md)
6. [Las migraciones no rompen la versión anterior](docs/decisiones/0006-migraciones-en-dos-pasos.md)
7. [La mesa se cobra sola, pero la cierra el mesero](docs/decisiones/0007-la-mesa-se-cobra-sola.md)
8. [Avisar cómo se va a pagar no es pagar](docs/decisiones/0008-avisar-no-es-pagar.md)
9. [Cada restaurante elige su aspecto, dentro de una lista](docs/decisiones/0009-la-esencia-de-cada-restaurante.md)
10. [No se guarda la cuenta de quien paga](docs/decisiones/0010-no-guardar-la-cuenta-de-quien-paga.md)

## Qué hace y qué falta

- Los comensales piden juntos, comparten platillos y dividen la cuenta por platillo, en partes iguales o por monto.
- Si el dueño lo enciende, la mesa se cobra sola: alguien propone entre cuántos dividir, cada quien acepta su parte y el mesero recibe un aviso cuando ya no falta nada.
- Cada quien elige con qué paga. CoDi se confirma solo; con transferencia, efectivo, tarjeta o el celular en la terminal, al mesero le llega un aviso y el pago cuenta cuando él confirma que recibió el dinero.
- El dueño cambia menú, marca, personal y accesos, y resuelve los pagos que necesitan revisión.

Falta un piloto en un restaurante. La tarjeta se cobra en la terminal del restaurante; la app no la cobra en línea. La notificación al banco solo se ha probado con el simulador, y el ticket no es un comprobante fiscal.

## Desarrollo sin Docker

Necesitas [uv](https://docs.astral.sh/uv/), Node 22 y un Postgres 16.

```bash
cd backend
uv sync --extra dev        # instala las versiones exactas de uv.lock
export DATABASE_URL=postgresql://postgres@localhost:5432/cuentas SECRET_KEY=$(uv run python -c "import secrets; print(secrets.token_urlsafe(48))") COOKIES_SEGURAS=0 PEY_MODO=simulado
uv run alembic upgrade head
DEMO=1 uv run python semilla.py   # restaurante de demo, imprime los accesos
uv run uvicorn app.main:crear_app --factory --reload
```

```bash
cd frontend
npm ci
npm run dev      # http://localhost:5173, manda /api al backend en :8000
```

## Primer restaurante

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
| `PEY_MODO` | `live` por omisión: cobra de verdad y pide `FERNET_KEYS`. `simulado` no sale a pey. |
| `COOKIES_SEGURAS` | `1` por omisión: cookies solo por https, HSTS y sin documentación pública de la API. `0` solo en desarrollo. |
| `CABECERA_IP` | Cabecera donde el proxy pone la IP del visitante, por ejemplo `CF-Connecting-IP`. Úsala solo si todas las peticiones pasan por ese proxy. |
| `TIEMPO_REAL` | `avisos` (por defecto): Postgres avisa a las pantallas en cuanto algo cambia. Usa `sondeo` si la base está detrás de un pooler como pgbouncer; las pantallas preguntan cada segundo. |
| `FORWARDED_ALLOW_IPS` | De qué redes se acepta `X-Forwarded-For`. La imagen trae las privadas. |
| `PRIVACIDAD_RESPONSABLE`, `PRIVACIDAD_DOMICILIO`, `PRIVACIDAD_CONTACTO` | Quién opera el servidor. Aparecen en `/privacidad` cuando están los tres. Los de cada restaurante los escribe su dueño en Panel → Acceso. |
| `REGISTROS` | `json` en la imagen, `texto` en la terminal. |
| `MIGRAR_AL_ARRANCAR` | `1` por omisión en la imagen. Con `0`, corre `alembic upgrade head` antes de desplegar. |
| `DEMO` | `1` crea el restaurante de demo. En un servidor también pide `DEMO_CLAVE_DUENO`, `DEMO_CLAVE_MESERO` y `DEMO_CLAVE_COCINA`. |

La lista completa está en [`backend/.env.example`](backend/.env.example).

### Cambiar la llave de cifrado

1. Pon `FERNET_KEYS=nueva,anterior` y reinicia. La app cifra con la nueva y lee las dos.
2. Corre `uv run python recifrar.py` en `backend`.
3. Deja `FERNET_KEYS=nueva` y reinicia. Guarda la anterior mientras conserves respaldos hechos con ella.

## Vigilarlo

| Ruta | Qué responde |
|---|---|
| `/api/salud` | El servidor está vivo. Es la que usa la plataforma para reiniciarlo. |
| `/api/salud/listo` | Está haciendo su trabajo: la base contesta, tiene todas las migraciones y la revisión de cobros dio una vuelta en los últimos 5 minutos. Si no, 503. Conecta aquí la alerta. |

Con `REGISTROS=json` sale una línea por suceso. Conviene avisar cuando aparezca alguno de estos valores en `evento`:

| `evento` | Qué significa |
|---|---|
| `error` | Una petición falló. Su `peticion` es la misma que recibió el navegador en `X-Request-Id`. |
| `dinero_no_cuadra` | La revisión diaria encontró una cuenta que no suma. Trae el id de la mesa. |
| `senales` | Cada 5 minutos: cobros vencidos sin resolver, pagos en revisión, incidencias, avisos de pey sin procesar y conexiones en uso. |

Los registros no llevan nombres, celulares ni el token de la mesa.

## Pruebas

Las del servidor borran las tablas de la base que usan, así que necesitan una propia. Por omisión es
`postgresql://postgres@localhost:5433/cuentas_test`; se cambia con `TEST_DATABASE_URL`.

```bash
docker run -d --rm --name cuentas-test -p 5433:5432 -e POSTGRES_HOST_AUTH_METHOD=trust -e POSTGRES_DB=cuentas_test postgres:16-alpine
cd backend
DATABASE_URL=postgresql://postgres@localhost:5433/cuentas_test uv run alembic upgrade head
uv run python -m pytest -q
uv run ruff check .
```

Las de la interfaz, y el tope de 90 kB para el JS que baja un comensal:

```bash
cd frontend
npm test
npm run build && npm run presupuesto
```

Las de navegador recorren la app a 375 px y revisan accesibilidad con axe. Usan la app de `docker compose up`:

```bash
npx playwright install chromium
npm run e2e
```

GitHub Actions corre todo esto en cada PR, con las auditorías de dependencias.

## Ajustes del restaurante

El dueño puede encender **Panel → Pagos → Mandar el cobro al banco del cliente**: quien paga recibe
una notificación en su app del banco y no necesita otro teléfono para escanear. Viene apagado; antes
de encenderlo conviene hacer un cobro de $1 con un banco real. El número de celular no se guarda.
Con `PEY_MODO=simulado` el banco no existe: `POST /api/dev/pagos/{id}/simular` confirma un cobro y es
lo que usan las pruebas. Esa ruta no existe con cobros reales.

En **Panel → Pagos → Formas de pago** el dueño elige qué más ofrece. La transferencia aparece al
guardar la CLABE del restaurante. CoDi aparece al conectar la cuenta de pey.

Cada restaurante le da su aspecto al menú en **Panel → Marca**: 14 estilos listos, colores (también los
saca del logo), 16 letras, forma y marco de las fotos, botones, ventanas, fondo, marca de agua,
animaciones, bienvenida, carga y textos. El cambio llega a los celulares al instante. Las impresoras térmicas ESC/POS de 58 u
80 mm se conectan desde **Panel → Impresora** por USB, Bluetooth/serie o el diálogo de impresión.

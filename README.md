# Cuentas Claras

Menú digital por QR para restaurantes: los comensales de una mesa piden juntos, la cocina recibe las rondas al instante y cada quien paga su parte con CoDi desde su celular.

Estado: en construcción. La propuesta completa (modelo del dinero, esquema, API y fases) está en el documento de diseño del proyecto.

## Desarrollo local

```
cd backend
pip install -e ".[dev]"
export DATABASE_URL=postgresql://postgres@localhost:5432/cuentas SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))") COOKIES_SEGURAS=0
alembic upgrade head
python semilla.py          # restaurante de demo, imprime los accesos
uvicorn app.main:crear_app --factory --reload
```

Pruebas (necesitan un Postgres; por omisión usan `postgresql://postgres@localhost:5433/cuentas_test`, cámbialo con `TEST_DATABASE_URL`):

```
cd backend && alembic upgrade head && python -m pytest -q
```

### Frontend

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173, manda /api al backend en :8000
npm test         # pruebas del codificador ESC/POS
```

- Comensal: `/mesa/<qr_token>` (celular).
- Negocio: `/negocio` (mesero, cocina y panel del dueño).

La marca de cada restaurante (colores, letra, forma, textos, propinas, logo) se edita en
**Panel → Marca** y llega a los celulares al instante. Las impresoras térmicas ESC/POS de 58 u
80 mm se conectan desde **Panel → Impresora** por USB, Bluetooth/serie o el diálogo de impresión.

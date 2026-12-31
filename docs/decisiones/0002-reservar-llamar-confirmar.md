# 2. Reservar, llamar al proveedor y confirmar por separado

**Contexto.** Crear un cobro CoDi depende de un servicio externo que puede tardar segundos. Si la transacción sigue abierta mientras contesta, esa conexión y la mesa quedan bloqueadas para todos.

**Decisión.** Cada cobro usa dos transacciones cortas. La primera aparta el monto. Después llamo a pey sin conexión ni candado. La segunda guarda el resultado o suelta lo apartado. Cada intento lleva una llave de idempotencia: repetirlo devuelve el mismo cobro.

**Consecuencias.** Un proveedor lento no detiene al resto del restaurante. A cambio hay estados intermedios, y si el servidor se apaga a media llamada, un proceso de fondo libera lo que quedó apartado.

**Código.** `backend/app/servicios/cobros.py`, `backend/app/servicios/conciliacion.py`.

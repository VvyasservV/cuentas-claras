# 4. Tiempo real con SSE y Postgres

**Contexto.** Cocina, meseros y comensales ven los mismos cambios. Si se pierde uno, un pedido no se prepara.

**Decisión.** Cada cambio escribe un evento en la misma transacción. Las pantallas lo reciben por SSE y piden los que siguen al último que vieron. Postgres avisa con `NOTIFY` que hay algo nuevo, y la tabla conserva el evento para quien estaba desconectado. Los eventos de un restaurante se escriben por turno, porque el orden de los ids y el de las confirmaciones pueden ser distintos.

**Por qué no Redis o WebSocket.** Las pantallas solo escuchan, y otro servicio agregaría una segunda fuente de verdad que mantener de acuerdo con la base.

**Consecuencias.** Hay un solo servicio que operar. Los pedidos de un restaurante se confirman uno tras otro durante un instante. Cambiaría de opinión con miles de pantallas por base o si hiciera falta mandar mensajes del navegador al servidor con muy poca demora.

**Código.** `backend/app/servicios/tiempo_real.py`, `frontend/src/eventos.ts`.

# 5. Las reglas del dinero también están en la base

**Contexto.** El código tiene varias rutas que tocan un pago: el comensal, el mesero, el webhook y el proceso de fondo. Basta con que una olvide una regla.

**Decisión.** Postgres comprueba que el total sea consumo más propina, que un pago cuadre con lo que cubrió, que haya un solo cobro activo por persona y que una transacción del banco no se registre dos veces. Una revisión diaria vuelve a comprobar las cuentas recientes y deja un error en los registros si alguna no cuadra.

**Consecuencias.** Un error de programación falla en vez de guardar dinero mal. Cambiar una regla pide una migración.

**Código.** `backend/app/modelos.py`, `backend/migraciones/versions/0005_pagos_fase4.py`, `backend/app/servicios/vigilancia.py`.

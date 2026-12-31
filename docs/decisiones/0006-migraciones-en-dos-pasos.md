# 6. Las migraciones no rompen la versión anterior

**Contexto.** Mientras se despliega, la versión anterior sigue atendiendo sobre la base ya migrada. Si la migración borra una columna que esa versión lee, falla hasta que termina el cambio.

**Decisión.** Primero se agrega o se vuelve opcional, y en la versión siguiente se borra. `restaurante.modo_cocina` es el ejemplo: la migración 0012 solo le da un valor por omisión, y la columna se borra después. Las que esperan su turno están en `POR_BORRAR`, en `migraciones/env.py`.

Al migrar se toma un candado de Postgres, así que dos servidores pueden arrancar a la vez. En CI, una base con los datos de ejemplo de la versión publicada se migra a la nueva.

**Consecuencias.** Borrar algo toma dos versiones. Por omisión la imagen migra al arrancar; con `MIGRAR_AL_ARRANCAR=0` se corre `alembic upgrade head` como paso previo.

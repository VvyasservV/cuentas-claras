"""Vuelve a cifrar las credenciales de pey con la primera llave de FERNET_KEYS.

Para cambiar la llave sin perder datos:
  1. FERNET_KEYS=nueva,anterior y reinicia la app: ya cifra con la nueva y lee las dos.
  2. python recifrar.py
  3. FERNET_KEYS=nueva y reinicia. Guarda la anterior mientras conserves respaldos hechos con ella.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config, db
from app.cifrado import Cifrador
from app.modelos import Restaurante


async def recifrar(s: AsyncSession, cifrador: Cifrador) -> int:
    """Todo o nada: si alguna no se puede leer, falla antes de guardar cambios."""
    filas = list(await s.scalars(
        select(Restaurante)
        .where(or_(Restaurante.pey_api_key_cifrada.is_not(None), Restaurante.pey_webhook_secret_cifrado.is_not(None)))
        .order_by(Restaurante.id)
        .with_for_update()
    ))
    for r in filas:
        if r.pey_api_key_cifrada:
            r.pey_api_key_cifrada = cifrador.cifrar(cifrador.descifrar(r.pey_api_key_cifrada))
        if r.pey_webhook_secret_cifrado:
            r.pey_webhook_secret_cifrado = cifrador.cifrar(cifrador.descifrar(r.pey_webhook_secret_cifrado))
    await s.commit()
    return len(filas)


async def main() -> None:
    cfg = config.cargar()
    cfg.validar()
    db.iniciar(cfg.database_url, cfg.db_schema)
    try:
        async with db.fabrica()() as s:
            print("Restaurantes con llaves cifradas de nuevo:", await recifrar(s, Cifrador(cfg.fernet_key)))
    finally:
        await db.cerrar()


if __name__ == "__main__":
    asyncio.run(main())

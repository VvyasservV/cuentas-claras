"""Crea un restaurante con su primer dueño. Se corre a mano: `python crear_dueno.py`.

La contraseña se pide en la terminal y no se muestra, para que no quede en el historial ni en el
registro del servidor. Al resto del equipo lo da de alta el dueño desde Panel → Personal.
"""

from __future__ import annotations

import asyncio
import getpass
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config, db
from app.modelos import Restaurante, UsuarioStaff
from app.servicios import personal


def _slug(nombre: str) -> str:
    sin_acentos = unicodedata.normalize("NFKD", nombre).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", sin_acentos).strip("-")[:60] or "restaurante"


async def crear(s: AsyncSession, restaurante: str, nombre: str, email: str, password: str) -> Restaurante:
    restaurante, nombre, email = restaurante.strip(), nombre.strip(), email.strip().lower()
    if not restaurante or not nombre or "@" not in email:
        raise ValueError("Faltan el restaurante, el nombre o un correo válido")
    if len(password) < personal.CLAVE_MIN:
        raise ValueError(f"La contraseña necesita al menos {personal.CLAVE_MIN} caracteres")
    if await s.scalar(select(UsuarioStaff.id).where(UsuarioStaff.email == email)):
        raise ValueError("Ese correo ya tiene una cuenta")
    if await s.scalar(select(Restaurante.id).where(Restaurante.slug == _slug(restaurante))):
        raise ValueError("Ya hay un restaurante con ese nombre")
    r = Restaurante(nombre=restaurante, slug=_slug(restaurante))
    s.add(r)
    await s.flush()
    s.add(UsuarioStaff(restaurante_id=r.id, email=email, nombre=nombre, rol="dueno", password_hash=await personal.resumir_clave(password)))
    await s.commit()
    return r


async def main() -> None:
    restaurante, nombre, email = input("Restaurante: "), input("Tu nombre: "), input("Correo: ")
    password = getpass.getpass("Contraseña: ")
    if password != getpass.getpass("Repítela: "):
        raise SystemExit("Las contraseñas no coinciden")
    cfg = config.cargar()
    db.iniciar(cfg.database_url, cfg.db_schema)
    try:
        async with db.fabrica()() as s:
            await crear(s, restaurante, nombre, email, password)
        print("Listo. Entra en /negocio con ese correo.")
    except ValueError as e:
        raise SystemExit(str(e)) from None
    finally:
        await db.cerrar()


if __name__ == "__main__":
    asyncio.run(main())

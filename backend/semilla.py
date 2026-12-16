"""Datos de demo: un restaurante, su personal, 6 mesas y un menú.

Uso: DATABASE_URL=... python semilla.py
Las contraseñas salen de DEMO_CLAVE_DUENO / DEMO_CLAVE_MESERO / DEMO_CLAVE_COCINA
(así el jurado tiene accesos fijos en Render); si no están, se generan al azar y se
imprimen una sola vez. Nunca se guardan en el repo.
"""

from __future__ import annotations

import asyncio
import os
import secrets

from sqlalchemy import select

from app import config, db
from app.modelos import Categoria, Mesa, Platillo, Restaurante, UsuarioStaff
from app.seguridad import hash_password

MENU = {
    "Para compartir": [
        ("Guacamole con totopos", "Aguacate, cebolla, cilantro y chile serrano.", 9000),
        ("Queso fundido", "Con chorizo y tortillas de harina.", 11000),
    ],
    "Tacos": [
        ("Tacos al pastor (3)", "Piña, cebolla y cilantro.", 8500),
        ("Tacos de suadero (3)", "Con salsa verde cruda.", 8500),
    ],
    "Fuertes": [
        ("Hamburguesa de la casa", "Res, queso, tocino y papas.", 18000),
        ("Pizza margarita", "Jitomate, mozzarella y albahaca.", 24000),
    ],
    "Bebidas": [
        ("Agua de horchata", "Vaso de 500 ml.", 4500),
        ("Cerveza artesanal", "Pregunta por la de temporada.", 7500),
    ],
}


async def main() -> None:
    cfg = config.cargar()
    db.iniciar(cfg.database_url, cfg.db_schema)
    async with db.fabrica()() as s:
        existente = await s.scalar(select(Restaurante).where(Restaurante.slug == "demo"))
        if existente:
            await _restaurante_demo(s, existente)
            print("Ya hay datos de demo.")
            return
        r = Restaurante(nombre="La Mesa de Demo", slug="demo", apertura_sesion="cliente")
        s.add(r)
        await s.flush()
        claves = {}
        for rol in ("dueno", "mesero", "cocina"):
            clave = os.environ.get(f"DEMO_CLAVE_{rol.upper()}") or secrets.token_urlsafe(9)
            claves[rol] = clave
            s.add(UsuarioStaff(restaurante_id=r.id, email=f"{rol}@demo.local", nombre=rol.capitalize(), password_hash=hash_password(clave), rol=rol))
        for n in range(1, 7):
            s.add(Mesa(restaurante_id=r.id, numero=str(n), qr_token=secrets.token_urlsafe(16)))
        for orden, (nombre, platillos) in enumerate(MENU.items()):
            c = Categoria(restaurante_id=r.id, nombre=nombre, orden=orden)
            s.add(c)
            await s.flush()
            for i, (pn, desc, precio) in enumerate(platillos):
                s.add(Platillo(restaurante_id=r.id, categoria_id=c.id, nombre=pn, descripcion=desc, precio_centavos=precio, orden=i))
        await s.flush()
        await _restaurante_demo(s, r)
        await s.commit()
        print("Listo. Accesos (guárdalos, no se vuelven a mostrar):")
        for rol, clave in claves.items():
            fija = bool(os.environ.get(f"DEMO_CLAVE_{rol.upper()}"))
            print(f"  {rol}@demo.local  {'(la de DEMO_CLAVE_' + rol.upper() + ')' if fija else clave}")
    await db.cerrar()


async def _restaurante_demo(s, r: Restaurante) -> None:
    """Con DEMO_RESTAURANTE=1 carga el restaurante ficticio del video (una vez por versión)."""
    if os.environ.get("DEMO_RESTAURANTE") != "1":
        return
    from demo import cargar

    if await cargar.aplicar(s, r):
        await s.commit()
        print("Restaurante de demo cargado:", cargar.datos()["nombre"])


if __name__ == "__main__":
    asyncio.run(main())

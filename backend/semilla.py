"""Datos de demo: un restaurante, su personal, 6 mesas y un menú.

Uso: DEMO=1 DATABASE_URL=... python semilla.py   (sin DEMO=1 no crea nada)
Las contraseñas salen de DEMO_CLAVE_DUENO / DEMO_CLAVE_MESERO / DEMO_CLAVE_COCINA. Si faltan y se
corre en una terminal, se generan al azar y se imprimen una sola vez; en un servidor no se crea la
demo, para que no queden en el registro. compose.yaml trae unas fijas que solo sirven en local.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import config, db
from app.modelos import Categoria, Mesa, Platillo, Restaurante, UsuarioStaff
from app.seguridad import hash_password

ROLES = ("dueno", "mesero", "cocina")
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


async def sembrar(s: AsyncSession, interactivo: bool | None = None) -> None:
    if "1" not in (os.environ.get("DEMO"), os.environ.get("DEMO_RESTAURANTE")):
        print("Sin datos de demo (DEMO=1 los crea). El primer dueño se crea con: python crear_dueno.py")
        return
    existente = await s.scalar(select(Restaurante).where(Restaurante.slug == "demo"))
    if existente:
        await _restaurante_demo(s, existente)
        print("Ya hay datos de demo.")
        return
    interactivo = sys.stdout.isatty() if interactivo is None else interactivo
    faltan = [v for v in (f"DEMO_CLAVE_{rol.upper()}" for rol in ROLES) if not os.environ.get(v)]
    if faltan and not interactivo:
        # Generarlas e imprimirlas las dejaría en el registro del proveedor.
        print("No se creó la demo: faltan", ", ".join(faltan))
        return
    # La demo se abre con solo escanear el QR; un restaurante real empieza pidiendo autorización.
    r = Restaurante(nombre="La Mesa de Demo", slug="demo", apertura_sesion="cliente", pide_codigo_sesion=False)
    s.add(r)
    await s.flush()
    claves = {}
    for rol in ROLES:
        claves[rol] = os.environ.get(f"DEMO_CLAVE_{rol.upper()}") or secrets.token_urlsafe(9)
        s.add(UsuarioStaff(restaurante_id=r.id, email=f"{rol}@demo.local", nombre=rol.capitalize(), password_hash=hash_password(claves[rol]), rol=rol))
    qr_fijo = os.environ.get("DEMO_QR") == "1"  # solo en la computadora de uno: el QR es lo que abre la mesa
    for n in range(1, 7):
        s.add(Mesa(restaurante_id=r.id, numero=str(n), qr_token=f"demo-{n}" if qr_fijo else secrets.token_urlsafe(16)))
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
        variable = f"DEMO_CLAVE_{rol.upper()}"
        print(f"  {rol}@demo.local  {'(la de ' + variable + ')' if os.environ.get(variable) else clave}")


async def main() -> None:
    cfg = config.cargar()
    db.iniciar(cfg.database_url, cfg.db_schema)
    async with db.fabrica()() as s:
        await sembrar(s)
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

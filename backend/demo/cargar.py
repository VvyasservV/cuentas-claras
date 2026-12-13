"""Restaurante ficticio para la demo y el video: "Brasa Nopal".

Se aplica una sola vez por versión al arrancar (lo llama semilla.py si DEMO_RESTAURANTE=1).
Queda marcado en la auditoría con la acción "demo.aplicada", así que si el dueño cambia
el menú o la marca desde el panel, el siguiente despliegue no le borra nada.

Los platillos viejos no se borran (puede haber pedidos que los usan): se archivan y sus
categorías se ocultan.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.modelos import Auditoria, Categoria, Imagen, Platillo, Restaurante
from app.servicios import marca as marcas

CARPETA = Path(__file__).parent
ACCION = "demo.aplicada"


def datos() -> dict:
    return json.loads((CARPETA / "restaurante.json").read_text(encoding="utf-8"))


async def _subir(s: AsyncSession, r: Restaurante, clave: str | None) -> str | None:
    if not clave:
        return None
    archivo = CARPETA / "fotos" / f"{clave}.webp"
    if not archivo.is_file():
        return None
    img = Imagen(restaurante_id=r.id, mime="image/webp", datos=archivo.read_bytes())
    s.add(img)
    await s.flush()
    return f"/api/imagenes/{img.id}"


async def ya_aplicada(s: AsyncSession, r: Restaurante, version: int) -> bool:
    filas = await s.scalars(select(Auditoria.despues).where(Auditoria.restaurante_id == r.id, Auditoria.accion == ACCION))
    return any((d or {}).get("version", 0) >= version for d in filas)


async def aplicar(s: AsyncSession, r: Restaurante) -> bool:
    d = datos()
    if await ya_aplicada(s, r, d["version"]):
        return False

    marca = dict(d["marca"])
    marca["portada_url"] = await _subir(s, r, d.get("portada"))
    marca["logo_url"] = await _subir(s, r, d.get("logo"))
    r.marca = marcas.Marca.model_validate(marca).model_dump(mode="json")
    r.nombre = d["nombre"]

    await s.execute(update(Platillo).where(Platillo.restaurante_id == r.id).values(archivado=True))
    await s.execute(update(Categoria).where(Categoria.restaurante_id == r.id).values(activa=False))
    total = 0
    for orden, cat in enumerate(d["menu"]):
        c = Categoria(restaurante_id=r.id, nombre=cat["categoria"], orden=orden)
        s.add(c)
        await s.flush()
        for i, (clave, nombre, descripcion, precio) in enumerate(cat["platillos"]):
            s.add(
                Platillo(
                    restaurante_id=r.id,
                    categoria_id=c.id,
                    nombre=nombre,
                    descripcion=descripcion,
                    precio_centavos=precio,
                    foto_url=await _subir(s, r, clave),
                    orden=i,
                )
            )
            total += 1
    s.add(Auditoria(restaurante_id=r.id, actor_tipo="sistema", accion=ACCION, despues={"version": d["version"], "platillos": total}))
    return True

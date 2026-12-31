"""Subir y servir imágenes del menú (fotos de platillos, fondo, portada y logo).

Se suben como el cuerpo crudo de la petición (Content-Type image/webp, jpeg o png) para no
depender de multipart. El navegador del dueño ya las reduce y comprime antes de mandarlas.
"""

from __future__ import annotations

import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy import Text, cast, delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cuerpos import leer
from app.db import sesion_db
from app.dependencias import con_rol
from app.modelos import Imagen, Platillo, Restaurante, UsuarioStaff

router = APIRouter(tags=["imagenes"])
dueno = con_rol("dueno")

TIPOS = {"image/webp", "image/jpeg", "image/png"}
MAX_BYTES = 1_572_864  # 1.5 MB, igual que la restricción de la tabla
MAX_CHICA = 204_800
MAX_POR_RESTAURANTE = 300
# Firmas de archivo: no basta con lo que diga el Content-Type.
FIRMAS = {"image/png": (b"\x89PNG\r\n\x1a\n",), "image/jpeg": (b"\xff\xd8\xff",), "image/webp": (b"RIFF",)}


def _firma_valida(mime: str, datos: bytes) -> bool:
    if mime == "image/webp":
        return datos[:4] == b"RIFF" and datos[8:12] == b"WEBP"
    return any(datos.startswith(f) for f in FIRMAS[mime])


async def _recibir(request: Request, maximo: int, error: str) -> tuple[str, bytes]:
    mime = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if mime not in TIPOS:
        raise HTTPException(415, "Sube una imagen WebP, JPG o PNG")
    datos = await leer(request, maximo, error)
    if not _firma_valida(mime, datos):
        raise HTTPException(415, "El archivo no parece una imagen válida")
    return mime, datos


@router.post("/api/panel/imagenes", status_code=201)
async def subir(request: Request, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    mime, datos = await _recibir(request, MAX_BYTES, "La imagen pesa más de 1.5 MB")
    cuantas = await db.scalar(select(func.count()).select_from(Imagen).where(Imagen.restaurante_id == staff.restaurante_id))
    if cuantas >= MAX_POR_RESTAURANTE:
        raise HTTPException(409, "Llegaste al límite de imágenes; borra las que no uses en Panel → Menú")
    img = Imagen(restaurante_id=staff.restaurante_id, mime=mime, datos=datos)
    db.add(img)
    await db.commit()
    return {"id": str(img.id), "url": f"/api/imagenes/{img.id}", "bytes": len(datos)}


@router.put("/api/panel/imagenes/{imagen_id}/chica", status_code=204)
async def subir_chica(imagen_id: uuid.UUID, request: Request, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    """Miniatura de una foto recién subida, en el mismo formato. La lista del menú baja esta."""
    mime, datos = await _recibir(request, MAX_CHICA, "La miniatura pesa más de 200 kB")
    img = await db.get(Imagen, imagen_id)
    if img is None or img.restaurante_id != staff.restaurante_id:
        raise HTTPException(404, "No existe esa imagen")
    if img.mime != mime or img.chica is not None:
        raise HTTPException(409, "Esa imagen no admite otra miniatura")
    img.chica = datos
    await db.commit()


@router.delete("/api/panel/imagenes/sin-uso")
async def borrar_sin_uso(staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    """Borra las que no están en ningún platillo ni en la marca.

    Respeta las de la última hora: pueden estar en un formulario que todavía no se guarda.
    """
    marca = await db.scalar(select(cast(Restaurante.marca, Text)).where(Restaurante.id == staff.restaurante_id))
    fotos = await db.scalars(select(Platillo.foto_url).where(Platillo.restaurante_id == staff.restaurante_id, Platillo.foto_url.is_not(None)))
    en_uso = "\n".join([marca or "", *fotos])
    viejas = await db.scalars(
        select(Imagen.id).where(Imagen.restaurante_id == staff.restaurante_id, Imagen.creado_en < func.now() - timedelta(hours=1))
    )
    sobran = [i for i in viejas if str(i) not in en_uso]
    await db.execute(delete(Imagen).where(Imagen.id.in_(sobran)))
    await db.commit()
    return {"borradas": len(sobran)}


@router.get("/api/imagenes/{imagen_id}")
async def ver(imagen_id: uuid.UUID, ancho: int | None = Query(default=None, ge=1), db: AsyncSession = Depends(sesion_db)):
    columna = func.coalesce(Imagen.chica, Imagen.datos) if ancho and ancho <= 320 else Imagen.datos
    img = (await db.execute(select(columna.label("datos"), Imagen.mime).where(Imagen.id == imagen_id))).one_or_none()
    if img is None:
        raise HTTPException(404, "No existe esa imagen")
    # Nunca cambian (cada subida es un id nuevo), así que se pueden guardar en caché un año.
    return Response(
        img.datos,
        media_type=img.mime,
        headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"},
    )

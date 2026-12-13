"""Subir y servir imágenes del menú (fotos de platillos, fondo, portada y logo).

Se suben como el cuerpo crudo de la petición (Content-Type image/webp, jpeg o png) para no
depender de multipart. El navegador del dueño ya las reduce y comprime antes de mandarlas.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import sesion_db
from app.dependencias import con_rol
from app.modelos import Imagen, UsuarioStaff

router = APIRouter(tags=["imagenes"])
dueno = con_rol("dueno")

TIPOS = {"image/webp", "image/jpeg", "image/png"}
MAX_BYTES = 1_572_864  # 1.5 MB, igual que la restricción de la tabla
MAX_POR_RESTAURANTE = 300
# Firmas de archivo: no basta con lo que diga el Content-Type.
FIRMAS = {"image/png": (b"\x89PNG\r\n\x1a\n",), "image/jpeg": (b"\xff\xd8\xff",), "image/webp": (b"RIFF",)}


def _firma_valida(mime: str, datos: bytes) -> bool:
    if mime == "image/webp":
        return datos[:4] == b"RIFF" and datos[8:12] == b"WEBP"
    return any(datos.startswith(f) for f in FIRMAS[mime])


@router.post("/api/panel/imagenes", status_code=201)
async def subir(request: Request, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    mime = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if mime not in TIPOS:
        raise HTTPException(415, "Sube una imagen WebP, JPG o PNG")
    largo = int(request.headers.get("content-length") or 0)
    if largo > MAX_BYTES:
        raise HTTPException(413, "La imagen pesa más de 1.5 MB")
    datos = await request.body()
    if not datos or len(datos) > MAX_BYTES:
        raise HTTPException(413, "La imagen pesa más de 1.5 MB")
    if not _firma_valida(mime, datos):
        raise HTTPException(415, "El archivo no parece una imagen válida")
    cuantas = await db.scalar(select(func.count()).select_from(Imagen).where(Imagen.restaurante_id == staff.restaurante_id))
    if cuantas >= MAX_POR_RESTAURANTE:
        raise HTTPException(409, "Llegaste al límite de imágenes; borra alguna que ya no uses")
    img = Imagen(restaurante_id=staff.restaurante_id, mime=mime, datos=datos)
    db.add(img)
    await db.commit()
    return {"id": str(img.id), "url": f"/api/imagenes/{img.id}", "bytes": len(datos)}


@router.get("/api/imagenes/{imagen_id}")
async def ver(imagen_id: uuid.UUID, db: AsyncSession = Depends(sesion_db)):
    img = await db.get(Imagen, imagen_id)
    if img is None:
        raise HTTPException(404, "No existe esa imagen")
    # Nunca cambian (cada subida es un id nuevo), así que se pueden guardar en caché un año.
    return Response(
        img.datos,
        media_type=img.mime,
        headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"},
    )

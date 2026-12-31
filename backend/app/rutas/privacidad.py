"""Lo que necesita la página del aviso de privacidad. Es pública: se lee antes de dar cualquier dato."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import sesion_db
from app.dependencias import config
from app.modelos import Restaurante
from app.servicios import privacidad

router = APIRouter(prefix="/api/privacidad", tags=["privacidad"])


@router.get("")
async def de_la_plataforma(request: Request):
    return {"plataforma": privacidad.plataforma(config(request))}


@router.get("/{slug}")
async def del_restaurante(slug: str, request: Request, db: AsyncSession = Depends(sesion_db)):
    r = await db.scalar(select(Restaurante).where(Restaurante.slug == slug))
    if r is None:
        raise HTTPException(404, "No encontramos ese restaurante")
    return {"restaurante": r.nombre, "responsable": privacidad.responsable_de(r.privacidad), "plataforma": privacidad.plataforma(config(request))}

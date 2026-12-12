"""Lo que usa el comensal desde su celular (/mesa/:qr_token)."""

from __future__ import annotations

import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import db as base, seguridad
from app.db import sesion_db
from app.dependencias import comensal_actual, config
from app.modelos import Categoria, Comensal, Platillo, SesionMesa
from app.servicios import sesiones, tiempo_real

router = APIRouter(prefix="/api", tags=["cliente"])


class Unirse(BaseModel):
    alias: str = Field(min_length=1, max_length=40)
    codigo: str | None = Field(default=None, max_length=4)


async def _menu(db: AsyncSession, restaurante_id: uuid.UUID) -> list[dict]:
    categorias = await db.scalars(
        select(Categoria).where(Categoria.restaurante_id == restaurante_id, Categoria.activa.is_(True)).order_by(Categoria.orden, Categoria.nombre)
    )
    platillos = await db.scalars(
        select(Platillo).where(Platillo.restaurante_id == restaurante_id, Platillo.archivado.is_(False)).order_by(Platillo.orden, Platillo.nombre)
    )
    por_categoria: dict[uuid.UUID, list[dict]] = {}
    for p in platillos:
        por_categoria.setdefault(p.categoria_id, []).append(
            {
                "id": str(p.id),
                "nombre": p.nombre,
                "descripcion": p.descripcion,
                "precio_centavos": p.precio_centavos,
                "foto_url": p.foto_url,
                "disponible": p.disponible,
            }
        )
    return [{"id": str(c.id), "nombre": c.nombre, "platillos": por_categoria.get(c.id, [])} for c in categorias]


@router.get("/mesas/{qr_token}")
async def ver_mesa(qr_token: str, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    mesa, restaurante = await sesiones.mesa_por_qr(db, qr_token)
    sesion = await sesiones.sesion_activa(db, mesa.id)
    mio = yo if (yo and sesion and yo.sesion_id == sesion.id) else None
    return {
        "restaurante": {"nombre": restaurante.nombre, "pide_codigo": restaurante.pide_codigo_sesion},
        "mesa": {"numero": mesa.numero},
        "sesion": await sesiones.snapshot(db, sesion, yo=mio.id) if mio else None,
        "sesion_activa": sesion is not None,
        "puede_abrir": restaurante.apertura_sesion != "mesero",
        "menu": await _menu(db, restaurante.id),
    }


@router.post("/mesas/{qr_token}/unirse")
async def unirse(qr_token: str, datos: Unirse, request: Request, response: Response, db: AsyncSession = Depends(sesion_db)):
    sesion, comensal, token = await sesiones.unirse(db, qr_token, datos.alias, datos.codigo)
    response.set_cookie(
        seguridad.COOKIE_COMENSAL,
        token,
        httponly=True,
        secure=config(request).cookies_seguras,
        samesite="lax",
        max_age=12 * 3600,
    )
    return await sesiones.snapshot(db, sesion, yo=comensal.id)


async def _sesion_del_comensal(db: AsyncSession, sesion_id: uuid.UUID, yo: Comensal | None) -> SesionMesa:
    if yo is None or yo.sesion_id != sesion_id:
        raise HTTPException(403, "Únete a la mesa escaneando el QR")
    sesion = await db.get(SesionMesa, sesion_id)
    if sesion is None:
        raise HTTPException(404, "Esta sesión no existe")
    return sesion


@router.get("/sesiones/{sesion_id}")
async def ver_sesion(sesion_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    sesion = await _sesion_del_comensal(db, sesion_id, yo)
    return await sesiones.snapshot(db, sesion, yo=yo.id)


@router.post("/sesiones/{sesion_id}/pedir-cuenta")
async def pedir_cuenta(sesion_id: uuid.UUID, db: AsyncSession = Depends(sesion_db), yo: Comensal | None = Depends(comensal_actual)):
    await _sesion_del_comensal(db, sesion_id, yo)
    sesion = await sesiones.pedir_cuenta(db, sesion_id)
    return await sesiones.snapshot(db, sesion, yo=yo.id)


@router.get("/sesiones/{sesion_id}/eventos")
async def eventos_sesion(
    sesion_id: uuid.UUID,
    db: AsyncSession = Depends(sesion_db),
    yo: Comensal | None = Depends(comensal_actual),
    last_event_id: int | None = Header(default=None),
):
    sesion = await _sesion_del_comensal(db, sesion_id, yo)
    inicial = None
    if last_event_id is None:
        datos = await sesiones.snapshot(db, sesion, yo=yo.id)
        inicial = f"event: sesion.snapshot\ndata: {json.dumps(datos, ensure_ascii=False)}\n\n"
    await db.close()
    return StreamingResponse(
        tiempo_real.stream(base.fabrica(), [tiempo_real.canal_sesion(sesion_id)], last_event_id, inicial),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

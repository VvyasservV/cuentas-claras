"""Pantalla de cocina (KDS): Nuevo, Preparando, Listo."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app import db as base
from app.db import sesion_db
from app.dependencias import con_rol, desde_evento, respuesta_sse
from app.modelos import UsuarioStaff
from app.servicios import pedidos, personal, tiempo_real

router = APIRouter(prefix="/api/cocina", tags=["cocina"])
cocina = con_rol("cocina", "mesero", "dueno")


class Estado(BaseModel):
    estado: str


class Disponible(BaseModel):
    disponible: bool


@router.get("/rondas")
async def tablero(staff: UsuarioStaff = Depends(cocina), db: AsyncSession = Depends(sesion_db)):
    return await pedidos.tablero(db, staff.restaurante_id)


@router.patch("/rondas/{ronda_id}")
async def mover(ronda_id: uuid.UUID, datos: Estado, staff: UsuarioStaff = Depends(cocina), db: AsyncSession = Depends(sesion_db)):
    ronda = await pedidos.cambiar_estado_ronda(db, staff, ronda_id, datos.estado)
    return await pedidos.tarjeta_cocina(db, ronda)


@router.get("/platillos")
async def platillos(staff: UsuarioStaff = Depends(cocina), db: AsyncSession = Depends(sesion_db)):
    """Lista corta para marcar agotados desde la cocina."""
    from sqlalchemy import select

    from app.modelos import Platillo

    filas = await db.scalars(
        select(Platillo).where(Platillo.restaurante_id == staff.restaurante_id, Platillo.archivado.is_(False)).order_by(Platillo.nombre)
    )
    return [{"id": str(p.id), "nombre": p.nombre, "disponible": p.disponible} for p in filas]


@router.patch("/platillos/{platillo_id}/disponible")
async def disponible(platillo_id: uuid.UUID, datos: Disponible, staff: UsuarioStaff = Depends(cocina), db: AsyncSession = Depends(sesion_db)):
    p = await pedidos.disponibilidad(db, staff, platillo_id, datos.disponible)
    return {"id": str(p.id), "disponible": p.disponible}


@router.get("/eventos")
async def eventos(
    request: Request,
    staff: UsuarioStaff = Depends(cocina),
    db: AsyncSession = Depends(sesion_db),
    desde: int | None = Depends(desde_evento),
):
    # La sesión con la que se validó al personal quedaría abierta mientras viva el stream.
    await db.close()
    canales = personal.canales(staff.id, tiempo_real.canal_cocina(staff.restaurante_id), tiempo_real.canal_menu(staff.restaurante_id))
    return respuesta_sse(tiempo_real.stream(base.fabrica(), canales, desde, vigente=personal.sigue_vigente(request.state.sesion_staff)))

from __future__ import annotations

from collections.abc import Callable

from fastapi import Cookie, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app import seguridad
from app.db import sesion_db
from app.modelos import Comensal, UsuarioStaff
from app.servicios import personal, sesiones


def config(request: Request):
    return request.app.state.config


def ip_de(request: Request) -> str:
    cabecera = config(request).cabecera_ip
    return (request.headers.get(cabecera) if cabecera else None) or (request.client.host if request.client else "")


async def staff_actual(
    request: Request,
    db: AsyncSession = Depends(sesion_db),
    cc_staff: str | None = Cookie(default=None),
) -> UsuarioStaff:
    # Se guarda en la petición para que las pantallas en vivo puedan revisar que siga abierta.
    request.state.sesion_staff = seguridad.leer_staff(cc_staff or "", config(request).secret_key)
    staff = await personal.por_sesion(db, request.state.sesion_staff)
    if staff is None:
        raise HTTPException(401, "Inicia sesión")
    return staff


def con_rol(*roles: str) -> Callable:
    async def dependencia(staff: UsuarioStaff = Depends(staff_actual)) -> UsuarioStaff:
        if staff.rol not in roles:
            raise HTTPException(403, "No tienes permiso para esto")
        return staff

    return dependencia


async def comensal_actual(
    db: AsyncSession = Depends(sesion_db),
    cc_comensal: str | None = Cookie(default=None),
) -> Comensal | None:
    return await sesiones.comensal_por_token(db, cc_comensal)

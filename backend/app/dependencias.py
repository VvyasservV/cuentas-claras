from __future__ import annotations

from collections.abc import AsyncIterator, Callable

from fastapi import Cookie, Depends, Header, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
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


def desde_evento(last_event_id: int | None = Header(default=None), desde: int | None = Query(default=None, ge=0)) -> int | None:
    """EventSource manda Last-Event-ID al reconectar solo; `desde` sirve cuando la pantalla abre otro."""
    return desde if last_event_id is None else last_event_id


def respuesta_sse(eventos: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(eventos, media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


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

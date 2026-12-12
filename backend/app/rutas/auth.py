from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import seguridad
from app.db import sesion_db
from app.dependencias import config, staff_actual
from app.modelos import UsuarioStaff

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Login(BaseModel):
    email: str
    password: str


def _yo(staff: UsuarioStaff) -> dict:
    return {"id": str(staff.id), "nombre": staff.nombre, "rol": staff.rol, "restaurante_id": str(staff.restaurante_id)}


@router.post("/login")
async def login(datos: Login, request: Request, response: Response, db: AsyncSession = Depends(sesion_db)):
    staff = await db.scalar(select(UsuarioStaff).where(UsuarioStaff.email == datos.email.strip().lower()))
    if staff is None or not staff.activo or not seguridad.verificar_password(datos.password, staff.password_hash):
        raise HTTPException(401, "Correo o contraseña incorrectos")
    cfg = config(request)
    response.set_cookie(
        seguridad.COOKIE_STAFF,
        seguridad.firmar_staff(str(staff.id), cfg.secret_key, cfg.duracion_sesion_staff_h),
        httponly=True,
        secure=cfg.cookies_seguras,
        samesite="lax",
        max_age=cfg.duracion_sesion_staff_h * 3600,
    )
    return _yo(staff)


@router.post("/logout", status_code=204)
async def logout(response: Response):
    response.delete_cookie(seguridad.COOKIE_STAFF)


@router.get("/yo")
async def yo(staff: UsuarioStaff = Depends(staff_actual)):
    return _yo(staff)

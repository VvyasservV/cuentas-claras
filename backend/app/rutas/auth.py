from __future__ import annotations

import uuid

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import seguridad
from app.db import sesion_db
from app.dependencias import config, ip_de, staff_actual
from app.modelos import UsuarioStaff
from app.servicios import limites, personal

router = APIRouter(prefix="/api/auth", tags=["auth"])


class Login(BaseModel):
    email: str = Field(max_length=200)
    password: str = Field(max_length=200)


class CambioClave(BaseModel):
    actual: str = Field(max_length=200)
    nueva: str = Field(min_length=personal.CLAVE_MIN, max_length=200)


def _yo(staff: UsuarioStaff) -> dict:
    return {"id": str(staff.id), "nombre": staff.nombre, "rol": staff.rol, "restaurante_id": str(staff.restaurante_id)}


def _poner_cookie(response: Response, cfg, sesion: uuid.UUID) -> None:
    response.set_cookie(
        seguridad.COOKIE_STAFF,
        seguridad.firmar_staff(str(sesion), cfg.secret_key, cfg.duracion_sesion_staff_h),
        httponly=True,
        secure=cfg.cookies_seguras,
        samesite="lax",
        max_age=cfg.duracion_sesion_staff_h * 3600,
    )


@router.post("/login")
async def login(datos: Login, request: Request, response: Response, db: AsyncSession = Depends(sesion_db)):
    cfg = config(request)
    email, ip = datos.email.strip().lower(), ip_de(request)
    # El límite corto es por correo y lugar, para que otra persona no pueda dejar fuera al dueño con
    # cinco intentos. Los otros dos frenan a quien reparte los intentos entre lugares o entre correos.
    aqui = limites.limite(cfg.secret_key, "login", f"{email}|{ip}", 5, 1)
    correo = limites.limite(cfg.secret_key, "login-correo", email, 30, 15)
    lugar = limites.limite(cfg.secret_key, "login-ip", ip, 60, 15)
    await limites.contar(db, aqui, correo, lugar)
    staff = await db.scalar(select(UsuarioStaff).where(UsuarioStaff.email == email, UsuarioStaff.activo.is_(True)))
    await db.commit()  # suelta la conexión mientras se calcula la contraseña
    if not await personal.clave_correcta(datos.password, staff.password_hash if staff else None) or not await personal.confirmar(db, staff):
        raise HTTPException(401, "Correo o contraseña incorrectos")
    await limites.olvidar(db, aqui, correo)
    sesion = await personal.abrir_sesion(db, staff, cfg.duracion_sesion_staff_h)
    await db.commit()
    _poner_cookie(response, cfg, sesion)
    return _yo(staff)


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, db: AsyncSession = Depends(sesion_db), cc_staff: str | None = Cookie(default=None)):
    await personal.cerrar_sesion(db, seguridad.leer_staff(cc_staff or "", config(request).secret_key))
    await db.commit()
    response.delete_cookie(seguridad.COOKIE_STAFF)


@router.get("/yo")
async def yo(staff: UsuarioStaff = Depends(staff_actual)):
    return _yo(staff)


@router.post("/clave", status_code=204)
async def cambiar_clave(datos: CambioClave, request: Request, response: Response, staff: UsuarioStaff = Depends(staff_actual), db: AsyncSession = Depends(sesion_db)):
    cfg = config(request)
    intentos = limites.limite(cfg.secret_key, "clave", str(staff.id), 5, 15)
    await limites.contar(db, intentos)
    sesion = await personal.cambiar_la_mia(db, staff, datos.actual, datos.nueva, cfg.duracion_sesion_staff_h)
    await limites.olvidar(db, intentos)
    await db.commit()
    _poner_cookie(response, cfg, sesion)

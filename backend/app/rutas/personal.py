"""El dueño da de alta a su equipo, cambia puestos y contraseñas, y quita accesos."""

from __future__ import annotations

import uuid
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import sesion_db
from app.dependencias import con_rol
from app.modelos import UsuarioStaff
from app.servicios import personal

router = APIRouter(prefix="/api/panel/personal", tags=["personal"])
dueno = con_rol("dueno")
Rol = Literal["dueno", "mesero", "cocina"]


class Alta(BaseModel):
    nombre: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=200, pattern=r"^\s*[^@\s]+@[^@\s]+\s*$")
    rol: Rol
    password: str = Field(min_length=personal.CLAVE_MIN, max_length=200)


class Edicion(BaseModel):
    nombre: str | None = Field(default=None, min_length=1, max_length=120)
    rol: Rol | None = None
    activo: bool | None = None

    @field_validator("*")
    @classmethod
    def _sin_nulos(cls, v):
        if v is None:
            raise ValueError("No puede ir vacío")
        return v


class Clave(BaseModel):
    password: str = Field(min_length=personal.CLAVE_MIN, max_length=200)


@router.get("")
async def ver(staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    return await personal.listar(db, staff)


@router.post("", status_code=201)
async def alta(datos: Alta, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    return personal.resumen(await personal.crear(db, staff, datos.nombre, datos.email, datos.rol, datos.password))


@router.patch("/{persona_id}")
async def editar(persona_id: uuid.UUID, datos: Edicion, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    return personal.resumen(await personal.editar(db, staff, persona_id, datos.model_dump(exclude_unset=True)))


@router.post("/{persona_id}/clave", status_code=204)
async def poner_clave(persona_id: uuid.UUID, datos: Clave, staff: UsuarioStaff = Depends(dueno), db: AsyncSession = Depends(sesion_db)):
    await personal.poner_clave(db, staff, persona_id, datos.password)

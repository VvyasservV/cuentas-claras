"""Cuentas y sesiones del personal.

Cada dispositivo tiene su propia sesión guardada. Salir cierra solo esa, porque en un restaurante
varias tabletas suelen compartir cuenta; desactivar a alguien o cambiar su contraseña cierra todas.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import seguridad
from app.modelos import Auditoria, Restaurante, SesionStaff, UsuarioStaff
from app.servicios import tiempo_real
from app.servicios.sesiones import ErrorSesion

CLAVE_MIN = 10

# scrypt usa CPU y 16 MB por contraseña: fuera del ciclo de eventos y de dos en dos.
_hilos = ThreadPoolExecutor(max_workers=2, thread_name_prefix="claves")
# Contra esto se compara cuando el correo no existe, para que tarde lo mismo que si existiera.
_NADIE = seguridad.hash_password(seguridad.nuevo_token())


async def clave_correcta(password: str, guardado: str | None) -> bool:
    bien = await asyncio.get_running_loop().run_in_executor(_hilos, seguridad.verificar_password, password, guardado or _NADIE)
    return bien and guardado is not None


async def resumir_clave(password: str) -> str:
    return await asyncio.get_running_loop().run_in_executor(_hilos, seguridad.hash_password, password)


async def confirmar(db: AsyncSession, staff: UsuarioStaff) -> bool:
    """Bloquea la cuenta y revisa que no haya cambiado mientras se calculaba la contraseña.

    Sin esto, quien estaba entrando con la contraseña anterior quedaría con una sesión abierta justo
    después de que se cerraran todas.
    """
    antes = staff.password_hash
    await db.refresh(staff, with_for_update=True)
    return staff.activo and staff.password_hash == antes


# --- sesiones --------------------------------------------------------------------------------------


async def abrir_sesion(db: AsyncSession, staff: UsuarioStaff, horas: int) -> uuid.UUID:
    ahora = datetime.now(timezone.utc)
    await db.execute(delete(SesionStaff).where(SesionStaff.staff_id == staff.id, SesionStaff.vence_en < ahora))
    sesion = SesionStaff(staff_id=staff.id, vence_en=ahora + timedelta(hours=horas))
    db.add(sesion)
    await db.flush()
    return sesion.id


async def por_sesion(db: AsyncSession, sesion_id: str | None) -> UsuarioStaff | None:
    if not sesion_id:
        return None
    return await db.scalar(
        select(UsuarioStaff)
        .join(SesionStaff, SesionStaff.staff_id == UsuarioStaff.id)
        .where(SesionStaff.id == uuid.UUID(sesion_id), SesionStaff.vence_en > datetime.now(timezone.utc), UsuarioStaff.activo.is_(True))
    )


def sigue_vigente(sesion_id: str | None) -> Callable[[AsyncSession], Awaitable[bool]]:
    """Para las pantallas en vivo: se revisa cada cierto tiempo que la sesión no se haya cerrado."""

    async def revisar(db: AsyncSession) -> bool:
        return await por_sesion(db, sesion_id) is not None

    return revisar


def canales(staff_id: uuid.UUID, *otros: str) -> list[str]:
    """Los canales de una pantalla del personal, más uno que suena si se cierra alguna de sus sesiones."""
    return [*otros, f"personal:{staff_id}"]


async def cerrar_sesion(db: AsyncSession, sesion_id: str | None) -> None:
    if sesion_id:
        de = await db.scalar(delete(SesionStaff).where(SesionStaff.id == uuid.UUID(sesion_id)).returning(SesionStaff.staff_id))
        if de:
            await tiempo_real.tocar_al_confirmar(db, *canales(de))


async def cerrar_todas(db: AsyncSession, staff_id: uuid.UUID) -> None:
    await db.execute(delete(SesionStaff).where(SesionStaff.staff_id == staff_id))
    await tiempo_real.tocar_al_confirmar(db, *canales(staff_id))


# --- cuentas (solo el dueño) -----------------------------------------------------------------------


def resumen(p: UsuarioStaff) -> dict:
    return {"id": str(p.id), "nombre": p.nombre, "email": p.email, "rol": p.rol, "activo": p.activo}


def _auditar(db: AsyncSession, dueno: UsuarioStaff, accion: str, antes=None, despues=None) -> None:
    db.add(Auditoria(restaurante_id=dueno.restaurante_id, actor_tipo="staff", actor_id=dueno.id, accion=accion, antes=antes, despues=despues))


async def _de_su_equipo(db: AsyncSession, dueno: UsuarioStaff, persona_id: uuid.UUID) -> UsuarioStaff:
    """Con el restaurante bloqueado: dos dueños no pueden desactivarse uno al otro a la vez."""
    await db.scalar(select(Restaurante.id).where(Restaurante.id == dueno.restaurante_id).with_for_update())
    await db.refresh(dueno)
    if not dueno.activo or dueno.rol != "dueno":
        raise ErrorSesion("Inicia sesión", 401)
    persona = await db.scalar(
        select(UsuarioStaff).where(UsuarioStaff.id == persona_id, UsuarioStaff.restaurante_id == dueno.restaurante_id)
    )
    if persona is None:
        raise ErrorSesion("Esa persona no existe", 404)
    return persona


async def listar(db: AsyncSession, dueno: UsuarioStaff) -> list[dict]:
    gente = await db.scalars(
        select(UsuarioStaff)
        .where(UsuarioStaff.restaurante_id == dueno.restaurante_id)
        .order_by(UsuarioStaff.activo.desc(), UsuarioStaff.nombre, UsuarioStaff.id)
    )
    return [resumen(p) for p in gente]


async def crear(db: AsyncSession, dueno: UsuarioStaff, nombre: str, email: str, rol: str, password: str) -> UsuarioStaff:
    email = email.strip().lower()
    if await db.scalar(select(UsuarioStaff.id).where(UsuarioStaff.email == email)):
        raise ErrorSesion("Ese correo ya tiene una cuenta")
    persona = UsuarioStaff(
        restaurante_id=dueno.restaurante_id, nombre=nombre.strip(), email=email, rol=rol, password_hash=await resumir_clave(password)
    )
    db.add(persona)
    await db.flush()
    _auditar(db, dueno, "personal.crear", despues=resumen(persona))
    await db.commit()
    return persona


async def editar(db: AsyncSession, dueno: UsuarioStaff, persona_id: uuid.UUID, cambios: dict) -> UsuarioStaff:
    persona = await _de_su_equipo(db, dueno, persona_id)
    if persona.id == dueno.id and ("activo" in cambios or "rol" in cambios):
        raise ErrorSesion("No puedes quitarte el acceso ni cambiar tu propio puesto")
    antes = resumen(persona)
    for campo, valor in cambios.items():
        setattr(persona, campo, valor.strip() if campo == "nombre" else valor)
    if not persona.activo or persona.rol != antes["rol"]:
        await cerrar_todas(db, persona.id)
    _auditar(db, dueno, "personal.editar", antes, resumen(persona))
    await db.commit()
    return persona


async def poner_clave(db: AsyncSession, dueno: UsuarioStaff, persona_id: uuid.UUID, password: str) -> None:
    nueva = await resumir_clave(password)
    persona = await _de_su_equipo(db, dueno, persona_id)
    if persona.id == dueno.id:
        raise ErrorSesion("Para cambiar tu contraseña escribe también la actual")
    persona.password_hash = nueva
    await cerrar_todas(db, persona.id)
    _auditar(db, dueno, "personal.clave", despues={"id": str(persona.id)})
    await db.commit()


async def cambiar_la_mia(db: AsyncSession, staff: UsuarioStaff, actual: str, nueva: str, horas: int) -> uuid.UUID:
    """Cierra las demás sesiones y devuelve la nueva de este dispositivo."""
    if not await clave_correcta(actual, staff.password_hash):
        raise ErrorSesion("Tu contraseña actual no es esa", 403)
    resumen_nuevo = await resumir_clave(nueva)
    if not await confirmar(db, staff):
        raise ErrorSesion("Tu cuenta cambió hace un momento. Vuelve a entrar.", 401)
    staff.password_hash = resumen_nuevo
    await cerrar_todas(db, staff.id)
    _auditar(db, staff, "personal.clave_propia", despues={"id": str(staff.id)})
    sesion = await abrir_sesion(db, staff, horas)
    await db.commit()
    return sesion

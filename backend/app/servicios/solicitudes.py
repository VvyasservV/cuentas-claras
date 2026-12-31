"""El comensal avisa que quiere pagar en la mesa: efectivo, terminal o transferencia.

Un aviso no es un pago: no aparta porciones ni baja lo que se debe. El pago nace cuando alguien
del equipo confirma que recibió el dinero, con el total que tenía a la vista.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dinero import pesos
from app.modelos import Pago, Restaurante, SesionMesa, SolicitudCobro, UsuarioStaff
from app.servicios import cobros, pagos, sesiones
from app.servicios.formas_pago import formas_de
from app.servicios.pagos import ErrorPago, Solicitud

METODO = {"efectivo": "efectivo", "tarjeta": "terminal", "wallet": "terminal", "spei": "spei"}


def _solicitud(s: SolicitudCobro) -> Solicitud:
    return Solicitud(
        metodo=METODO[s.forma], opcion=s.opcion, pagador_id=s.comensal_id, beneficiario_id=None,
        monto=s.monto_centavos, personas=s.personas, propina_porcentaje=s.propina_porcentaje, propina_monto=None,
    )


async def _abierta(db: AsyncSession, sesion_id: uuid.UUID, comensal_id: uuid.UUID) -> SolicitudCobro | None:
    return await db.scalar(
        select(SolicitudCobro).where(SolicitudCobro.sesion_id == sesion_id, SolicitudCobro.comensal_id == comensal_id, SolicitudCobro.estado == "abierta")
    )


def _retirar(s: SolicitudCobro) -> None:
    s.estado, s.atendida_en = "cancelada", datetime.now(timezone.utc)


async def pedir(
    db: AsyncSession, sesion_id: uuid.UUID, comensal_id: uuid.UUID, forma: str, opcion: str,
    *, monto: int | None = None, personas: int | None = None, propina_porcentaje: int | None = None,
) -> None:
    """Deja un aviso por persona: el nuevo reemplaza al anterior."""
    sesion = await sesiones.bloquear_sesion(db, sesion_id)
    if sesion.estado == "cerrada":
        raise ErrorPago("La cuenta de esta mesa ya está cerrada")
    if not formas_de((await db.get(Restaurante, sesion.restaurante_id)).formas_pago).ofrece(forma):
        raise ErrorPago("El restaurante no recibe esa forma de pago; elige otra")
    if anterior := await _abierta(db, sesion_id, comensal_id):
        _retirar(anterior)
        await db.flush()
    nueva = SolicitudCobro(
        restaurante_id=sesion.restaurante_id, sesion_id=sesion_id, comensal_id=comensal_id, forma=forma, opcion=opcion,
        monto_centavos=monto, personas=personas, propina_porcentaje=propina_porcentaje, total_centavos=0, estado="abierta",
    )
    nueva.total_centavos = (await cobros.cotizar(db, sesion_id, _solicitud(nueva)))["total_centavos"]
    db.add(nueva)
    await sesiones.cambio(db, sesion, "sesion.cobro_pedido")
    await db.commit()


async def retirar(db: AsyncSession, sesion_id: uuid.UUID, comensal_id: uuid.UUID) -> None:
    sesion = await sesiones.bloquear_sesion(db, sesion_id)
    if abierta := await _abierta(db, sesion_id, comensal_id):
        _retirar(abierta)
        await sesiones.cambio(db, sesion)
    await db.commit()


async def _del_personal(db: AsyncSession, staff: UsuarioStaff, solicitud_id: uuid.UUID) -> tuple[SesionMesa, SolicitudCobro]:
    """Siempre la sesión antes que el aviso, como en los pagos: mismo orden, sin interbloqueos."""
    donde = (SolicitudCobro.id == solicitud_id, SolicitudCobro.restaurante_id == staff.restaurante_id)
    sesion_id = await db.scalar(select(SolicitudCobro.sesion_id).where(*donde))
    if sesion_id is None:
        raise ErrorPago("Ese aviso no existe", 404)
    sesion = await sesiones.bloquear_sesion(db, sesion_id, staff.restaurante_id)
    return sesion, await db.scalar(select(SolicitudCobro).where(*donde).execution_options(populate_existing=True))


async def cobrar(db: AsyncSession, staff: UsuarioStaff, solicitud_id: uuid.UUID, total_visto: int, referencia: str | None) -> tuple[Pago, bool]:
    """El personal recibió el dinero. Devuelve (pago, nuevo): repetirlo no cobra dos veces."""
    sesion, s = await _del_personal(db, staff, solicitud_id)
    if s.estado == "cobrada":
        return await db.get(Pago, s.pago_id), False
    if s.estado == "cancelada":
        raise ErrorPago("Cambió de forma de pago, así que este aviso ya no vale")
    actor = sesiones.Actor("staff", staff.id)
    pago, _ = await pagos.reservar(
        db, sesion.id, _solicitud(s), actor, operacion_id=f"aviso:{s.id}", referencia=referencia, restaurante_id=staff.restaurante_id
    )
    if pago.total_centavos != total_visto:
        # Alguien pagó o pidió algo mientras tanto. No se cobra una cantidad que nadie vio.
        total = pago.total_centavos
        await db.rollback()
        await db.refresh(staff)
        sesion, s = await _del_personal(db, staff, solicitud_id)
        if s.estado == "abierta":
            s.total_centavos = total
            await sesiones.cambio(db, sesion)
        await db.commit()
        raise ErrorPago(f"La cuenta cambió: ahora son {pesos(total)}. Confírmalo con quien paga y vuelve a cobrar")
    await sesiones.cambio(db, sesion, "sesion.pago")
    await db.commit()
    return pago, True


async def descartar(db: AsyncSession, staff: UsuarioStaff, solicitud_id: uuid.UUID) -> uuid.UUID:
    """El mesero quita un aviso que ya no aplica. No toca dinero."""
    sesion, s = await _del_personal(db, staff, solicitud_id)
    if s.estado == "abierta":
        _retirar(s)
        sesiones.auditar(db, sesion, sesiones.Actor("staff", staff.id), "aviso_cobro.descartado", antes={"forma": s.forma, "total": s.total_centavos})
        await sesiones.cambio(db, sesion)
    await db.commit()
    return sesion.id

"""Cambiar quién paga un platillo que ya está en cocina.

Regla: lo que decide una persona se aplica solo si nadie más termina pagando más. Si alguien pagaría
más, queda como propuesta hasta que cada persona afectada la acepte. El mesero no pasa por aquí.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modelos import Comensal, Item, PropuestaReparto, SesionMesa
from app.servicios import consumo, pedidos, reparto
from app.servicios.sesiones import ErrorSesion, cambio

# Al repartir centavos que no caben exactos, el que sobra puede cambiar de persona.
TOLERANCIA = 1


async def repartir(db: AsyncSession, sesion_id: uuid.UUID, yo: Comensal, item_id: uuid.UUID, participantes: list[tuple[uuid.UUID, int]]) -> bool:
    """True si el reparto se aplicó; False si quedó como propuesta."""
    sesion = await pedidos.sesion_editable(db, sesion_id, yo)
    item = await pedidos.item_de_sesion(db, sesion, item_id)
    personas = await pedidos.validar_participantes(db, sesion, participantes)
    if item.ronda_id is None or item.cancelado:
        await pedidos.aplicar_reparto(db, sesion, yo, item, participantes)
        return True

    antes = {p.comensal_id: p.monto_centavos for p in await consumo.porciones_activas(db, item.id)}
    nuevas = reparto.porciones_de_item(consumo.importe_item(item), pedidos.ordenados(participantes))
    afectados = [c for c, monto in nuevas.items() if c != yo.id and monto > antes.get(c, 0) + TOLERANCIA]
    if not afectados:
        await pedidos.aplicar_reparto(db, sesion, yo, item, participantes)
        return True

    sin_celular = [personas[c].alias for c in afectados if personas[c].sin_telefono]
    if sin_celular:
        raise ErrorSesion(f"{', '.join(sin_celular)} no puede aceptarlo desde un celular; pídele al mesero que lo reparta")
    await pedidos.revisar_reparto(db, item, participantes)
    pendiente = await db.scalar(select(PropuestaReparto).where(PropuestaReparto.item_id == item.id, PropuestaReparto.estado == "pendiente"))
    if pendiente is not None:
        if pendiente.propuesta_por != yo.id:
            raise ErrorSesion("Alguien más ya propuso otro reparto de este platillo; primero hay que responderlo")
        _resolver(pendiente, "retirada")
        await db.flush()
    db.add(PropuestaReparto(
        sesion_id=sesion.id, item_id=item.id, propuesta_por=yo.id, por_aceptar=[str(c) for c in afectados],
        participantes=[{"comensal_id": str(c), "partes": p} for c, p in participantes],
    ))
    await cambio(db, sesion)
    await db.commit()
    return False


def _resolver(propuesta: PropuestaReparto, estado: str) -> None:
    propuesta.estado = estado
    propuesta.resuelta_en = datetime.now(timezone.utc)


async def _pendiente(db: AsyncSession, sesion_id: uuid.UUID, yo: Comensal, propuesta_id: uuid.UUID) -> tuple[SesionMesa, PropuestaReparto]:
    sesion = await pedidos.sesion_editable(db, sesion_id, yo)
    propuesta = await db.get(PropuestaReparto, propuesta_id, populate_existing=True)
    if propuesta is None or propuesta.sesion_id != sesion.id:
        raise ErrorSesion("Esa propuesta no existe", 404)
    if propuesta.estado != "pendiente":
        raise ErrorSesion("Esa propuesta ya no está pendiente")
    return sesion, propuesta


async def aceptar(db: AsyncSession, sesion_id: uuid.UUID, yo: Comensal, propuesta_id: uuid.UUID) -> None:
    sesion, propuesta = await _pendiente(db, sesion_id, yo, propuesta_id)
    if str(yo.id) not in propuesta.por_aceptar:
        raise ErrorSesion("Esta propuesta la responde alguien más", 403)
    propuesta.por_aceptar = [c for c in propuesta.por_aceptar if c != str(yo.id)]
    if propuesta.por_aceptar:
        await cambio(db, sesion)
        await db.commit()
        return
    _resolver(propuesta, "aceptada")
    await db.flush()
    item = await db.get(Item, propuesta.item_id)
    await pedidos.aplicar_reparto(db, sesion, yo, item, [(uuid.UUID(p["comensal_id"]), p["partes"]) for p in propuesta.participantes])


async def rechazar(db: AsyncSession, sesion_id: uuid.UUID, yo: Comensal, propuesta_id: uuid.UUID) -> None:
    """La rechaza quien tendría que aceptarla, o la retira quien la hizo."""
    sesion, propuesta = await _pendiente(db, sesion_id, yo, propuesta_id)
    if yo.id == propuesta.propuesta_por:
        _resolver(propuesta, "retirada")
    elif str(yo.id) in propuesta.por_aceptar:
        _resolver(propuesta, "rechazada")
    else:
        raise ErrorSesion("Esta propuesta la responde alguien más", 403)
    await cambio(db, sesion)
    await db.commit()

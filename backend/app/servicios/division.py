"""Dividir la cuenta entre todos con un solo acuerdo por mesa.

El número de personas vive aquí y no en cada pantalla. Se guarda cuántas partes son, no cuánto vale
cada una: la parte es lo que falta entre las partes que nadie ha tomado, así que siempre suma exacto,
difiere a lo más un centavo y, si piden algo más, solo cambia lo que no se ha pagado.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.ext.asyncio import AsyncSession

from app.modelos import Division, DivisionRespuesta, Restaurante, SesionMesa
from app.servicios import consumo
from app.servicios.sesiones import Actor, ErrorSesion, auditar, bloquear_sesion, cambio


async def _nueva(db: AsyncSession, sesion: SesionMesa, personas: int, actor: Actor, anterior: Division | None) -> Division:
    if anterior is not None:
        anterior.terminada_en = datetime.now(timezone.utc)
        await db.flush()
    division = Division(sesion_id=sesion.id, personas=personas, acordada_por=actor.id if actor.tipo == "comensal" else None)
    db.add(division)
    await db.flush()
    return division


async def partes_libres(
    db: AsyncSession, sesion: SesionMesa, personas: int | None, *, crear_como: Actor | None = None
) -> tuple[int | None, uuid.UUID | None]:
    """Entre cuántas partes se divide lo que falta, y a qué acuerdo pertenece el pago.

    El acuerdo de la mesa manda sobre el número que traiga la pantalla. Si no hay, el primer pago lo
    crea con ese número (`crear_como`, con el candado de la sesión tomado); al cotizar solo se calcula.
    """
    restaurante = await db.get(Restaurante, sesion.restaurante_id)
    if not restaurante.dividir_por_acuerdo:
        return personas, None
    division, tomadas = await consumo.division_activa(db, sesion.id)
    if division is not None and tomadas < division.personas:
        return division.personas - tomadas, division.id
    if personas is None:
        raise ErrorSesion("Elige entre cuántas personas se divide", 422)
    if crear_como is None:
        return personas, None
    return personas, (await _nueva(db, sesion, personas, crear_como, division)).id


async def acordar(db: AsyncSession, sesion_id: uuid.UUID, personas: int, actor: Actor, restaurante_id: uuid.UUID | None = None) -> Division:
    """Fija o cambia entre cuántos se divide. Lo ya pagado (o con un QR vigente) no se mueve."""
    sesion = await bloquear_sesion(db, sesion_id, restaurante_id)
    if sesion.estado not in ("abierta", "cuenta_pedida"):
        raise ErrorSesion("La mesa no está abierta")
    if not (await db.get(Restaurante, sesion.restaurante_id)).dividir_por_acuerdo:
        raise ErrorSesion("Este restaurante no usa la división acordada")
    division, tomadas = await consumo.division_activa(db, sesion.id)
    antes = {"personas": division.personas} if division else None
    if division is None or tomadas >= division.personas:
        division = await _nueva(db, sesion, personas, actor, division)
    elif personas <= tomadas:
        raise ErrorSesion(f"Ya hay {tomadas} partes pagadas o por pagarse; elige un número mayor")
    else:
        division.personas = personas
        division.acordada_por = actor.id if actor.tipo == "comensal" else None
    auditar(db, sesion, actor, "division.acordada", antes, {"personas": personas})
    await cambio(db, sesion)
    await db.commit()
    return division


async def responder(db: AsyncSession, sesion_id: uuid.UUID, comensal_id: uuid.UUID, personas: int, acepta: bool) -> None:
    """Un comensal acepta su parte, o avisa que pagará de otra forma. No detiene el pago de los demás."""
    sesion = await bloquear_sesion(db, sesion_id)
    if not (await db.get(Restaurante, sesion.restaurante_id)).mesa_autonoma:
        raise ErrorSesion("Este restaurante no pide aceptar la división")
    division, tomadas = await consumo.division_activa(db, sesion.id)
    if sesion.estado not in ("abierta", "cuenta_pedida") or division is None or tomadas >= division.personas:
        raise ErrorSesion("Ya no hay una división por aceptar")
    if division.personas != personas:
        raise ErrorSesion(f"La división cambió: ahora es entre {division.personas}")
    respuesta = await db.get(DivisionRespuesta, (division.id, comensal_id))
    if respuesta is None:
        respuesta = DivisionRespuesta(division_id=division.id, comensal_id=comensal_id)
        db.add(respuesta)
    elif (respuesta.personas, respuesta.acepta) == (personas, acepta):
        return
    respuesta.personas, respuesta.acepta, respuesta.en = personas, acepta, datetime.now(timezone.utc)
    await cambio(db, sesion)
    await db.commit()

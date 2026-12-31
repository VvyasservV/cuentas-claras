"""Eventos para SSE. Postgres es la fuente de verdad: un evento se guarda en la misma
transacción que el cambio, y el stream solo lee la tabla `evento`."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modelos import Evento

INTERVALO_S = 1.0
PING_CADA_S = 20.0
REVISAR_CADA_S = 15.0
RETENCION = timedelta(hours=24)


def canal_sesion(sesion_id: uuid.UUID) -> str:
    return f"sesion:{sesion_id}"


def canal_piso(restaurante_id: uuid.UUID) -> str:
    return f"piso:{restaurante_id}"


def publicar(
    db: AsyncSession,
    restaurante_id: uuid.UUID,
    canal: str,
    tipo: str,
    payload: dict[str, Any],
    sesion_version: int | None = None,
) -> None:
    db.add(Evento(restaurante_id=restaurante_id, canal=canal, tipo=tipo, payload=payload, sesion_version=sesion_version))


async def eventos_desde(db: AsyncSession, canales: Sequence[str], desde_id: int, limite: int = 200) -> list[Evento]:
    filas = await db.scalars(
        select(Evento).where(Evento.canal.in_(canales), Evento.id > desde_id).order_by(Evento.id).limit(limite)
    )
    return list(filas)


async def ultimo_id(db: AsyncSession, canales: Sequence[str]) -> int:
    fila = await db.scalar(select(Evento.id).where(Evento.canal.in_(canales)).order_by(Evento.id.desc()).limit(1))
    return fila or 0


def formatear(evento: Evento) -> str:
    datos = json.dumps(evento.payload, default=str, ensure_ascii=False)
    return f"id: {evento.id}\nevent: {evento.tipo}\ndata: {datos}\n\n"


async def stream(
    fabrica: async_sessionmaker[AsyncSession],
    canales: Sequence[str],
    desde_id: int | None,
    snapshot: str | None = None,
    vigente: Callable[[AsyncSession], Awaitable[bool]] | None = None,
) -> AsyncIterator[str]:
    """Si llega Last-Event-ID se reenvía lo que faltó; si no, se manda el snapshot y se sigue de ahí.

    Con `vigente` el stream termina si el permiso se quitó mientras la pantalla estaba abierta.
    """
    async with fabrica() as db:
        if desde_id is None:
            desde_id = await ultimo_id(db, canales)
            if snapshot:
                yield snapshot
    espera = 0.0
    reloj = asyncio.get_running_loop().time
    revisar_en = reloj() + REVISAR_CADA_S
    while True:
        async with fabrica() as db:
            if vigente is not None and reloj() >= revisar_en:
                if not await vigente(db):
                    return
                revisar_en = reloj() + REVISAR_CADA_S
            nuevos = await eventos_desde(db, canales, desde_id)
        for e in nuevos:
            desde_id = e.id
            yield formatear(e)
        if nuevos:
            espera = 0.0
            continue
        await asyncio.sleep(INTERVALO_S)
        espera += INTERVALO_S
        if espera >= PING_CADA_S:
            espera = 0.0
            yield ": ping\n\n"


async def purgar(db: AsyncSession) -> None:
    await db.execute(delete(Evento).where(Evento.creado_en < datetime.now(timezone.utc) - RETENCION))

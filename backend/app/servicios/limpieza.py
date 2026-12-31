"""Borra cada tanto lo que ya cumplió su plazo, aunque nadie esté usando la app."""

from __future__ import annotations

import asyncio
import logging
from typing import Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.servicios import limites, tiempo_real

log = logging.getLogger("cuentas.limpieza")
CADA_S = tiempo_real.PURGAR_CADA_S


async def ciclo(fabrica_fn: Callable[[], async_sessionmaker[AsyncSession]]) -> None:
    while True:
        for que, purgar in (("eventos", tiempo_real.purgar), ("límites", limites.purgar)):
            try:
                if n := await purgar(fabrica_fn()):
                    log.info("%s borrados: %s", que, n)
            except Exception:  # noqa: BLE001 - se registra y se reintenta en la siguiente vuelta
                log.exception("la limpieza de %s falló", que)
        await asyncio.sleep(CADA_S)

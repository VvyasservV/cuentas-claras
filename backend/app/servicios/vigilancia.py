"""Saber que algo anda mal antes de que lo diga un cliente.

- `Pulso`: hace cuánto terminó bien la última vuelta del barrido de cobros.
- `senales`: lo que se está atorando, a los registros cada 5 minutos.
- `revisar_dinero`: una vez al día comprueba que las cuentas con movimiento reciente cuadren.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from alembic.script import ScriptDirectory
from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app import db as base
from app.modelos import IncidenciaCobro, Pago, WebhookRecibido
from app.registros import suceso
from app.servicios import pagos

log = logging.getLogger("cuentas.vigilancia")

BARRIDO_DETENIDO_S = 300
SENALES_CADA_S = 300
DINERO_CADA_S = 86_400
MOVIMIENTO_RECIENTE = timedelta(days=2)
ATORADO = timedelta(minutes=10)
MIGRACIONES = Path(__file__).resolve().parents[2] / "migraciones"


class Pulso:
    def __init__(self, cada_s: int, reloj: Callable[[], float] = time.monotonic):
        self._reloj, self._ultima = reloj, reloj()  # al arrancar tiene el mismo plazo que después
        self.exigido = cada_s > 0
        self.limite = max(BARRIDO_DETENIDO_S, cada_s * 5)

    def dio_vuelta(self) -> None:
        self._ultima = self._reloj()

    @property
    def hace_s(self) -> int:
        return round(self._reloj() - self._ultima)

    @property
    def bien(self) -> bool:
        return not self.exigido or self.hace_s <= self.limite


@lru_cache
def _versiones() -> tuple[str | None, frozenset[str]]:
    guiones = ScriptDirectory(str(MIGRACIONES))
    return guiones.get_current_head(), frozenset(r.revision for r in guiones.walk_revisions())


async def esquema_al_dia(db: AsyncSession) -> bool:
    """Falso si a la base le faltan migraciones. Una versión desconocida es más nueva que este código:
    pasa mientras se despliega, y las migraciones no rompen la versión anterior."""
    ultima, conocidas = _versiones()
    actual = await db.scalar(text("select version_num from alembic_version"))
    return actual == ultima or (actual is not None and actual not in conocidas)


async def permisos_completos(db: AsyncSession) -> bool:
    """¿La cuenta con la que entra la app puede escribir en todo su esquema? Sin los contadores de
    folios la app arranca y lee bien, pero no puede abrir mesas ni cobrar."""
    return bool(await db.scalar(text(
        "select bool_and(case relkind when 'S' then has_sequence_privilege(oid, 'USAGE') else has_table_privilege(oid, 'INSERT') end) "
        "from pg_class where relkind in ('r', 'S') and relnamespace = current_schema()::regnamespace"
    )))


async def listo(fabrica: async_sessionmaker[AsyncSession], pulso: Pulso) -> dict[str, Any]:
    estado = {"base": False, "esquema": False, "permisos": False, "barrido": pulso.bien, "barrido_hace_s": pulso.hace_s}
    try:
        async with asyncio.timeout(3), fabrica() as db:
            estado["esquema"] = await esquema_al_dia(db)
            estado["permisos"] = await permisos_completos(db)
            estado["base"] = True
    except Exception as e:  # noqa: BLE001 - cualquier falla significa lo mismo: no está listo
        suceso(log, logging.ERROR, "base_sin_respuesta", "la base no respondió", error=e)
    return {"listo": estado["base"] and estado["esquema"] and estado["permisos"] and estado["barrido"], **estado}


async def senales(fabrica: async_sessionmaker[AsyncSession]) -> dict[str, int]:
    hace = datetime.now(timezone.utc) - ATORADO

    def cuantos(modelo, *condiciones):
        return select(func.count()).select_from(modelo).where(*condiciones).scalar_subquery()

    async with fabrica() as db:
        fila = (await db.execute(select(
            cuantos(Pago, Pago.estado == "pendiente", Pago.expira_en < hace).label("cobros_vencidos"),
            cuantos(Pago, Pago.estado == "en_revision").label("en_revision"),
            cuantos(IncidenciaCobro, IncidenciaCobro.estado == "abierta").label("incidencias"),
            cuantos(WebhookRecibido, WebhookRecibido.procesado_en.is_(None), WebhookRecibido.recibido_en < hace).label("webhooks_pendientes"),
        ))).one()
    return {**fila._mapping, "conexiones": base.motor().pool.checkedout()}


async def revisar_dinero(fabrica: async_sessionmaker[AsyncSession]) -> tuple[int, int]:
    """Cuántas cuentas revisó y cuántas no cuadran. No corrige nada: solo avisa."""
    desde = datetime.now(timezone.utc) - MOVIMIENTO_RECIENTE
    async with fabrica() as db:
        ids: list[uuid.UUID] = list(await db.scalars(select(Pago.sesion_id).where(or_(Pago.creado_en >= desde, Pago.pagado_en >= desde)).distinct()))
    malas = 0
    for sesion_id in ids:
        async with fabrica() as db:
            # Una sola foto de la base: si entra un pago a media revisión no parece un error.
            await db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
            problemas = await pagos.revisar_invariantes(db, sesion_id)
        if problemas:
            malas += 1
            suceso(log, logging.ERROR, "dinero_no_cuadra", "una cuenta no cuadra", sesion=str(sesion_id), problemas=problemas)
    return len(ids), malas


async def ciclo(fabrica_fn: Callable[[], async_sessionmaker[AsyncSession]]) -> None:
    revisado: float | None = None
    while True:
        await asyncio.sleep(SENALES_CADA_S)
        try:
            suceso(log, logging.INFO, "senales", "señales", **await senales(fabrica_fn()))
            if revisado is None or time.monotonic() - revisado >= DINERO_CADA_S:
                cuentas, malas = await revisar_dinero(fabrica_fn())
                revisado = time.monotonic()
                suceso(log, logging.INFO, "dinero_revisado", "revisión diaria del dinero", cuentas=cuentas, no_cuadran=malas)
        except Exception as e:  # noqa: BLE001 - se registra y se reintenta en la siguiente vuelta
            suceso(log, logging.ERROR, "vigilancia_fallo", "la vigilancia falló", error=e)

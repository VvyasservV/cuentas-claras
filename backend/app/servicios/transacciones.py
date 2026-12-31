"""Dinero que reporta pey: un solo camino para el webhook, el barrido y la cancelación.

Toda transacción pagada termina en un pago, en saldo a favor o en la bandeja del dueño.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

import httpx
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modelos import IncidenciaCobro, Pago, SesionMesa
from app.servicios import pagos, sesiones
from app.servicios.evidencia import resumen
from app.servicios.pey import ClientePey, PeyError, RespuestaDesconocida, a_centavos

log = logging.getLogger("cuentas.transacciones")

SISTEMA = sesiones.Actor("sistema")
ERRORES_PEY = (PeyError, httpx.TimeoutException, httpx.TransportError)


async def avisar(db: AsyncSession, sesion_id: uuid.UUID) -> None:
    sesion = await db.get(SesionMesa, sesion_id)
    await db.refresh(sesion)
    await sesiones.cambio(db, sesion, "sesion.pago")


def _metadata_externa(tx: dict[str, Any]) -> dict[str, Any]:
    meta = tx.get("metadata") or {}
    return meta.get("externalMetadata") or meta


async def _buscar_pago(db: AsyncSession, restaurante_id: uuid.UUID, tx: dict[str, Any], codi_id: str | None) -> Pago | None:
    """Empareja por el IDC del QR, por la transacción (cobro al banco) o por el pago_id que mandamos en la metadata. Solo del mismo restaurante."""
    candidatos = [c for c in (codi_id, tx.get("payableId"), str(tx["id"])) if c]
    condiciones = [Pago.pey_cobro_id.in_(candidatos)] if candidatos else []
    try:
        pago_id = _metadata_externa(tx).get("pago_id")
        if pago_id:
            condiciones.append(Pago.id == uuid.UUID(str(pago_id)))
    except ValueError:
        pass
    if not condiciones:
        return None
    return await db.scalar(select(Pago).where(Pago.restaurante_id == restaurante_id, or_(*condiciones)).limit(1))


def monto(tx: dict[str, Any]) -> int | None:
    """Centavos que reporta pey, o None si el monto no se entiende."""
    try:
        return a_centavos(tx.get("amount", 0))
    except (ArithmeticError, ValueError):
        return None


async def _registrada(db: AsyncSession, tx_id: str) -> bool:
    return bool(
        await db.scalar(select(Pago.id).where(Pago.pey_transaccion_id == tx_id))
        or await db.scalar(select(IncidenciaCobro.id).where(IncidenciaCobro.transaccion_id == tx_id))
    )


async def _incidencia(db: AsyncSession, restaurante_id: uuid.UUID, tx: dict[str, Any], codi_id: str | None, sesion_id: uuid.UUID | None = None) -> None:
    await db.execute(
        insert(IncidenciaCobro)
        .values(
            id=uuid.uuid4(),
            restaurante_id=restaurante_id,
            transaccion_id=str(tx["id"]),
            pey_cobro_id=codi_id,
            monto_centavos=monto(tx),
            moneda=tx.get("currency"),
            payload=resumen(tx),
            estado="abierta",
            sesion_id=sesion_id,
        )
        .on_conflict_do_nothing(index_elements=["transaccion_id"])
    )


async def aplicar_transaccion(db: AsyncSession, restaurante_id: uuid.UUID, tx: dict[str, Any], codi_id: str | None) -> str:
    """Aplica una transacción PAID ya verificada con pey. Idempotente por transactionId.

    Es el único camino por el que entra dinero de pey: lo usan el webhook, el barrido y la
    cancelación. Se decide con el candado del pago tomado, porque dos transacciones del mismo QR
    pueden llegar a la vez y solo una es el pago; la otra se queda en la bandeja.
    """
    tx_id = str(tx.get("id") or "").strip()
    if not tx_id:
        raise ValueError("pey mandó una transacción sin id")
    if await _registrada(db, tx_id):
        return "duplicado"
    pago = await _buscar_pago(db, restaurante_id, tx, codi_id)
    if pago is None:
        await _incidencia(db, restaurante_id, tx, codi_id)
        return "incidencia"
    _, pago = await pagos.bloquear_pago(db, pago.id)
    if await _registrada(db, tx_id):  # otro aviso de la misma transacción llegó primero
        return "duplicado"
    if pago.estado == "en_revision" and pago.pey_transaccion_id is None:
        # Se mandó a revisión sin evidencia y ahora sí apareció el dinero: queda con el mismo pago.
        pago.pey_transaccion_id = tx_id
        pago.motivo = "pey ya reporta este pago; falta que lo confirmes"
        pago.resolucion = {"transaccion": resumen(tx)}
        await db.flush()
        return "en_revision"
    if pago.estado in ("pagado", "en_revision"):
        # Otra transacción para un pago ya resuelto (lo pagaron dos veces): dinero sin pago.
        await _incidencia(db, restaurante_id, tx, codi_id, pago.sesion_id)
        return "incidencia"
    monto_ok = monto(tx) == pago.total_centavos and (tx.get("currency") or "MXN") == "MXN"
    if not monto_ok:
        if pago.estado == "pendiente":
            await pagos.liberar(db, pago.id, "en_revision", f"pey reporta {tx.get('amount')} {tx.get('currency')}, no el monto del pago", SISTEMA)
            pago.pey_transaccion_id = tx_id
            pago.resolucion = {"transaccion": resumen(tx)}
            await db.flush()
            await avisar(db, pago.sesion_id)
            return "en_revision"
        await _incidencia(db, restaurante_id, tx, codi_id, pago.sesion_id)
        return "incidencia"
    meta = tx.get("metadata") or {}
    await pagos.confirmar(db, pago.id, SISTEMA, pey_transaccion_id=tx_id, clave_rastreo=meta.get("trackingKey"))
    await avisar(db, pago.sesion_id)
    return "pagado"


async def aplicar_pagadas(fabrica: async_sessionmaker[AsyncSession], restaurante_id: uuid.UUID, idc: str, pagadas: list[dict[str, Any]]) -> set[str]:
    """Cada transacción en su propio commit: si una falla, las demás quedan registradas."""
    resultados = set()
    for tx in pagadas:
        try:
            async with fabrica() as db:
                resultados.add(await aplicar_transaccion(db, restaurante_id, tx, idc))
                await db.commit()
        except Exception:  # noqa: BLE001 - el cobro queda pendiente y quien llama decide qué hacer con él
            log.exception("no se pudo aplicar una transacción del cobro %s", idc)
    return resultados


async def pagadas_del_cobro(cliente: ClientePey, canal: str, cobro_id: str) -> list[dict[str, Any]]:
    """Las transacciones pagadas de un cobro. Un QR puede tener varias; uno al banco es una sola."""
    transacciones = [await cliente.transaccion(cobro_id)] if canal == "banco" else await cliente.transacciones_qr(cobro_id)
    if not all(isinstance(t, dict) for t in transacciones):
        raise RespuestaDesconocida("pey mandó una transacción que no se entiende")
    return [t for t in transacciones if str(t.get("status", "")).upper() == "PAID"]

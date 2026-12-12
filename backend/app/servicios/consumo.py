"""Lectura del consumo de una sesión (carrito, rondas, porciones) para snapshots y saldos.

No modifica nada; lo usan sesiones.snapshot y pedidos.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modelos import Item, Porcion, Ronda
from app.servicios import reparto


async def comprometido_por_porcion(db: AsyncSession, porcion_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Aplicado + reservado por porción. Sin pagos todavía (fase 4) siempre es 0."""
    return {}


async def items_de_sesion(db: AsyncSession, sesion_id: uuid.UUID) -> tuple[list[Item], dict[uuid.UUID, list[Porcion]]]:
    items = list(await db.scalars(select(Item).where(Item.sesion_id == sesion_id).order_by(Item.creado_en, Item.id)))
    porciones: dict[uuid.UUID, list[Porcion]] = defaultdict(list)
    if items:
        filas = await db.scalars(select(Porcion).where(Porcion.item_id.in_([i.id for i in items])).order_by(Porcion.comensal_id))
        for p in filas:
            porciones[p.item_id].append(p)
    return items, porciones


def importe_item(item: Item) -> int:
    return reparto.importe(item.precio_unitario_centavos, item.cantidad, item.cancelado)


def _item_json(item: Item, porciones: list[Porcion]) -> dict[str, Any]:
    return {
        "id": str(item.id),
        "platillo_id": str(item.platillo_id),
        "nombre": item.nombre_snapshot,
        "precio_unitario_centavos": item.precio_unitario_centavos,
        "cantidad": item.cantidad,
        "importe_centavos": importe_item(item),
        "notas": item.notas,
        "cancelado": item.cancelado,
        "agregado_por": str(item.agregado_por_comensal) if item.agregado_por_comensal else None,
        "porciones": [{"comensal_id": str(p.comensal_id), "partes": p.partes, "monto_centavos": p.monto_centavos} for p in porciones],
    }


async def detalle(db: AsyncSession, sesion_id: uuid.UUID) -> dict[str, Any]:
    items, porciones = await items_de_sesion(db, sesion_id)
    rondas = list(await db.scalars(select(Ronda).where(Ronda.sesion_id == sesion_id).order_by(Ronda.numero)))
    por_ronda: dict[uuid.UUID, list[dict]] = defaultdict(list)
    carrito = []
    consumo = 0
    por_comensal: dict[str, int] = defaultdict(int)
    for item in items:
        j = _item_json(item, porciones[item.id])
        if item.ronda_id is None:
            carrito.append(j)
            continue
        por_ronda[item.ronda_id].append(j)
        consumo += j["importe_centavos"]
        for p in porciones[item.id]:
            por_comensal[str(p.comensal_id)] += p.monto_centavos
    return {
        "carrito": carrito,
        "rondas": [
            {"id": str(r.id), "numero": r.numero, "estado": r.estado, "enviada_en": r.enviada_en.isoformat(), "items": por_ronda[r.id]}
            for r in rondas
        ],
        "cuenta": {"consumo_centavos": consumo, "por_comensal": dict(por_comensal), "pagado_centavos": 0, "saldo_centavos": consumo},
    }


async def saldo_pendiente(db: AsyncSession, sesion_id: uuid.UUID) -> int:
    return (await detalle(db, sesion_id))["cuenta"]["saldo_centavos"]

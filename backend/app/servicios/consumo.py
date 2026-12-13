"""Lectura del consumo de una sesión (carrito, rondas, porciones) para snapshots y saldos.

No modifica nada; lo usan sesiones.snapshot y pedidos.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modelos import AplicacionPago, Item, MovimientoSaldo, Pago, Porcion, Ronda
from app.servicios import reparto


# Si el servidor se cae a media llamada a pey, el intento no debe apartar porciones para siempre:
# después de este margen deja de contar y el barrido lo marca como fallido.
MARGEN_CREANDO = timedelta(minutes=2)


def _vigente():
    """Pagos que cuentan: los pagados y las reservas vivas (cobro en creación o QR sin vencer)."""
    ahora = datetime.now(timezone.utc)
    return or_(
        Pago.estado == "pagado",
        and_(Pago.estado == "pendiente", Pago.expira_en > ahora),
        and_(Pago.estado == "creando_cobro", Pago.creado_en > ahora - MARGEN_CREANDO),
    )


async def aplicado_y_reservado(db: AsyncSession, porcion_ids: list[uuid.UUID], excluir_pago: uuid.UUID | None = None) -> dict[uuid.UUID, tuple[int, int]]:
    """(aplicado, reservado) por porción."""
    if not porcion_ids:
        return {}
    q = (
        select(AplicacionPago.porcion_id, Pago.estado, func.sum(AplicacionPago.monto_centavos))
        .join(Pago, Pago.id == AplicacionPago.pago_id)
        .where(AplicacionPago.porcion_id.in_(porcion_ids), _vigente())
        .group_by(AplicacionPago.porcion_id, Pago.estado)
    )
    if excluir_pago is not None:
        q = q.where(Pago.id != excluir_pago)
    resultado: dict[uuid.UUID, list[int]] = defaultdict(lambda: [0, 0])
    for porcion_id, estado, total in await db.execute(q):
        resultado[porcion_id][0 if estado == "pagado" else 1] += int(total)
    return {k: (v[0], v[1]) for k, v in resultado.items()}


async def comprometido_por_porcion(db: AsyncSession, porcion_ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Aplicado + reservado por porción."""
    return {k: a + r for k, (a, r) in (await aplicado_y_reservado(db, porcion_ids)).items()}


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


def _item_json(item: Item, porciones: list[Porcion], pagos: dict[uuid.UUID, tuple[int, int]]) -> dict[str, Any]:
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
        "porciones": [
            {
                "id": str(p.id),
                "comensal_id": str(p.comensal_id),
                "partes": p.partes,
                "monto_centavos": p.monto_centavos,
                "pagado_centavos": pagos.get(p.id, (0, 0))[0],
                "reservado_centavos": pagos.get(p.id, (0, 0))[1],
            }
            for p in porciones
        ],
    }


async def detalle(db: AsyncSession, sesion_id: uuid.UUID) -> dict[str, Any]:
    items, porciones = await items_de_sesion(db, sesion_id)
    pagos = await aplicado_y_reservado(db, [p.id for ps in porciones.values() for p in ps])
    rondas = list(await db.scalars(select(Ronda).where(Ronda.sesion_id == sesion_id).order_by(Ronda.numero)))
    por_ronda: dict[uuid.UUID, list[dict]] = defaultdict(list)
    carrito = []
    consumo = pagado = reservado = 0
    por_comensal: dict[str, dict[str, int]] = defaultdict(lambda: {"consumo_centavos": 0, "pagado_centavos": 0, "pendiente_centavos": 0})
    for item in items:
        j = _item_json(item, porciones[item.id], pagos)
        if item.ronda_id is None:
            carrito.append(j)
            continue
        por_ronda[item.ronda_id].append(j)
        consumo += j["importe_centavos"]
        if item.cancelado:
            continue  # lo que se le pagó ya regresó como saldo a favor (cancelacion)
        for p in porciones[item.id]:
            a, r = pagos.get(p.id, (0, 0))
            fila = por_comensal[str(p.comensal_id)]
            fila["consumo_centavos"] += p.monto_centavos
            fila["pagado_centavos"] += a
            fila["pendiente_centavos"] += p.monto_centavos - a
            pagado += a
            reservado += r
    return {
        "carrito": carrito,
        "rondas": [
            {"id": str(r.id), "numero": r.numero, "estado": r.estado, "enviada_en": r.enviada_en.isoformat(), "items": por_ronda[r.id]}
            for r in rondas
        ],
        "cuenta": {
            "consumo_centavos": consumo,
            "pagado_centavos": pagado,
            "reservado_centavos": reservado,
            "saldo_centavos": consumo - pagado,
            "por_comensal": dict(por_comensal),
            "saldo_a_favor": await saldos_a_favor(db, sesion_id),
        },
        "pagos": await pagos_de_sesion(db, sesion_id),
    }


async def saldos_a_favor(db: AsyncSession, sesion_id: uuid.UUID) -> dict[str, int]:
    """Saldo a favor por comensal (suma del libro), solo los que no están en cero."""
    filas = await db.execute(
        select(MovimientoSaldo.comensal_id, func.sum(MovimientoSaldo.monto_centavos))
        .where(MovimientoSaldo.sesion_id == sesion_id)
        .group_by(MovimientoSaldo.comensal_id)
    )
    return {str(c): int(t) for c, t in filas if t}


async def pagos_de_sesion(db: AsyncSession, sesion_id: uuid.UUID) -> list[dict[str, Any]]:
    """Quién ya pagó, sin datos bancarios."""
    filas = await db.scalars(
        select(Pago).where(Pago.sesion_id == sesion_id, Pago.estado.in_(("creando_cobro", "pendiente", "pagado"))).order_by(Pago.creado_en)
    )
    ahora = datetime.now(timezone.utc)
    return [
        {
            "id": str(p.id),
            "pagador_id": str(p.pagador_id) if p.pagador_id else None,
            "beneficiario_id": str(p.beneficiario_id) if p.beneficiario_id else None,
            "metodo": p.metodo,
            "estado": "expirado" if p.estado == "pendiente" and p.expira_en and p.expira_en <= ahora else p.estado,
            "monto_consumo_centavos": p.monto_consumo_centavos,
            "propina_centavos": p.propina_centavos,
        }
        for p in filas
    ]


async def saldo_pendiente(db: AsyncSession, sesion_id: uuid.UUID) -> int:
    return (await detalle(db, sesion_id))["cuenta"]["saldo_centavos"]

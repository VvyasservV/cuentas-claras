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

from app.modelos import AplicacionPago, Division, DivisionRespuesta, Item, MovimientoSaldo, Pago, Porcion, PropuestaReparto, Restaurante, Ronda, SesionMesa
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


async def items_de_sesiones(db: AsyncSession, ids: list[uuid.UUID]) -> tuple[list[Item], dict[uuid.UUID, list[Porcion]]]:
    items = list(await db.scalars(select(Item).where(Item.sesion_id.in_(ids)).order_by(Item.creado_en, Item.id)))
    porciones: dict[uuid.UUID, list[Porcion]] = defaultdict(list)
    if items:
        filas = await db.scalars(select(Porcion).where(Porcion.item_id.in_([i.id for i in items]), Porcion.retirada.is_(False)).order_by(Porcion.comensal_id))
        for p in filas:
            porciones[p.item_id].append(p)
    return items, porciones


async def porciones_activas(db: AsyncSession, item_id: uuid.UUID) -> list[Porcion]:
    return list(await db.scalars(select(Porcion).where(Porcion.item_id == item_id, Porcion.retirada.is_(False))))


async def division_activa(db: AsyncSession, sesion_id: uuid.UUID) -> tuple[Division | None, int]:
    """El acuerdo vigente de la mesa y cuántas partes ya se tomaron (pagadas o con un cobro vivo)."""
    division = await db.scalar(
        select(Division)
        .join(SesionMesa, SesionMesa.id == Division.sesion_id)
        .join(Restaurante, Restaurante.id == SesionMesa.restaurante_id)
        .where(Division.sesion_id == sesion_id, Division.terminada_en.is_(None), Restaurante.dividir_por_acuerdo.is_(True))
    )
    if division is None:
        return None, 0
    return division, int(await db.scalar(select(func.count()).select_from(Pago).where(Pago.division_id == division.id, _vigente())))


async def _divisiones_json(db: AsyncSession, ids: list[uuid.UUID], disponible: dict[uuid.UUID, int]) -> dict[uuid.UUID, dict[str, Any]]:
    filas = (await db.execute(
        select(Division, Restaurante.mesa_autonoma)
        .join(SesionMesa, SesionMesa.id == Division.sesion_id)
        .join(Restaurante, Restaurante.id == SesionMesa.restaurante_id)
        .where(Division.sesion_id.in_(ids), Division.terminada_en.is_(None), Restaurante.dividir_por_acuerdo.is_(True))
    )).all()
    divisiones = [d for d, _ in filas]
    if not divisiones:
        return {}
    respuestas = await _respuestas(db, [d for d, autonoma in filas if autonoma])
    tomadas = dict((await db.execute(
        select(Pago.division_id, func.count()).where(Pago.division_id.in_([d.id for d in divisiones]), _vigente()).group_by(Pago.division_id)
    )).all())
    resultado = {}
    for d in divisiones:
        restantes = d.personas - tomadas.get(d.id, 0)
        if restantes > 0:
            resultado[d.sesion_id] = {
                "personas": d.personas,
                "tomadas": d.personas - restantes,
                "restantes": restantes,
                "cuota_centavos": reparto.cuota(disponible[d.sesion_id], restantes),
                "acordada_por": str(d.acordada_por) if d.acordada_por else None,
            }
            if d.id in respuestas:
                resultado[d.sesion_id]["respuestas"] = respuestas[d.id]
    return resultado


async def _respuestas(db: AsyncSession, divisiones: list[Division]) -> dict[uuid.UUID, dict[str, bool]]:
    """Quién aceptó su parte. Proponer la división o pagar una parte cuenta como aceptar."""
    if not divisiones:
        return {}
    resultado: dict[uuid.UUID, dict[str, bool]] = {d.id: {} for d in divisiones}
    for division_id, comensal_id, acepta in await db.execute(
        select(DivisionRespuesta.division_id, DivisionRespuesta.comensal_id, DivisionRespuesta.acepta)
        .join(Division, Division.id == DivisionRespuesta.division_id)
        .where(Division.id.in_(resultado), DivisionRespuesta.personas == Division.personas)
    ):
        resultado[division_id][str(comensal_id)] = acepta
    for division_id, comensal_id in await db.execute(
        select(Pago.division_id, Pago.pagador_id).where(Pago.division_id.in_(resultado), Pago.pagador_id.is_not(None), _vigente())
    ):
        resultado[division_id][str(comensal_id)] = True
    for d in divisiones:
        if d.acordada_por:
            resultado[d.id].setdefault(str(d.acordada_por), True)
    return resultado


async def _propuestas_json(db: AsyncSession, ids: list[uuid.UUID], items: list[Item]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    por_id = {i.id: i for i in items}
    resultado: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for p in await db.scalars(
        select(PropuestaReparto)
        .where(PropuestaReparto.sesion_id.in_(ids), PropuestaReparto.estado == "pendiente")
        .order_by(PropuestaReparto.creada_en)
    ):
        resultado[p.sesion_id].append({
            "id": str(p.id),
            "item_id": str(p.item_id),
            "propuesta_por": str(p.propuesta_por),
            "por_aceptar": p.por_aceptar,
            "montos": reparto.porciones_de_item(
                importe_item(por_id[p.item_id]), sorted((x["comensal_id"], x["partes"]) for x in p.participantes)
            ),
        })
    return resultado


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
    return (await detalles(db, [sesion_id]))[sesion_id]


async def detalles(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """Carrito, rondas y cuenta de varias mesas. Las consultas no dependen de cuántas sean."""
    items, porciones = await items_de_sesiones(db, ids)
    pagos = await aplicado_y_reservado(db, [p.id for ps in porciones.values() for p in ps])
    items_de: dict[uuid.UUID, list[Item]] = defaultdict(list)
    for i in items:
        items_de[i.sesion_id].append(i)
    rondas: dict[uuid.UUID, list[Ronda]] = defaultdict(list)
    for r in await db.scalars(select(Ronda).where(Ronda.sesion_id.in_(ids)).order_by(Ronda.numero)):
        rondas[r.sesion_id].append(r)
    saldos, pagos_de = await _saldos(db, ids), await _pagos_json(db, ids)
    resultado, disponible = {}, {}
    for s in ids:
        resultado[s], disponible[s] = _cuenta(items_de[s], porciones, pagos, rondas[s])
        resultado[s]["cuenta"]["saldo_a_favor"] = saldos[s]
        resultado[s]["pagos"] = pagos_de[s]
    divisiones = await _divisiones_json(db, ids, disponible)
    propuestas = await _propuestas_json(db, ids, items)
    for s in ids:
        resultado[s]["division"] = divisiones.get(s)
        resultado[s]["propuestas"] = propuestas[s]
    return resultado


def _cuenta(items: list[Item], porciones: dict[uuid.UUID, list[Porcion]], pagos: dict[uuid.UUID, tuple[int, int]], rondas: list[Ronda]) -> tuple[dict[str, Any], int]:
    """El estado de una mesa con lo ya leído, y cuánto queda por pagar o reservar."""
    por_ronda: dict[uuid.UUID, list[dict]] = defaultdict(list)
    carrito = []
    consumo = pagado = reservado = disponible = 0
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
            disponible += max(0, p.monto_centavos - a - r)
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
        },
    }, disponible


async def _saldos(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, int]]:
    filas = await db.execute(
        select(MovimientoSaldo.sesion_id, MovimientoSaldo.comensal_id, func.sum(MovimientoSaldo.monto_centavos))
        .where(MovimientoSaldo.sesion_id.in_(ids))
        .group_by(MovimientoSaldo.sesion_id, MovimientoSaldo.comensal_id)
    )
    resultado: dict[uuid.UUID, dict[str, int]] = defaultdict(dict)
    for s, c, total in filas:
        if total:
            resultado[s][str(c)] = int(total)
    return resultado


async def saldos_a_favor(db: AsyncSession, sesion_id: uuid.UUID) -> dict[str, int]:
    """Saldo a favor por comensal (suma del libro), solo los que no están en cero."""
    return (await _saldos(db, [sesion_id]))[sesion_id]


async def _pagos_json(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, list[dict[str, Any]]]:
    """Quién ya pagó, sin datos bancarios."""
    ahora = datetime.now(timezone.utc)
    resultado: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for p in await db.scalars(
        select(Pago).where(Pago.sesion_id.in_(ids), Pago.estado.in_(("creando_cobro", "pendiente", "pagado"))).order_by(Pago.creado_en)
    ):
        resultado[p.sesion_id].append({
            "id": str(p.id),
            "pagador_id": str(p.pagador_id) if p.pagador_id else None,
            "beneficiario_id": str(p.beneficiario_id) if p.beneficiario_id else None,
            "metodo": p.metodo,
            "estado": "expirado" if p.estado == "pendiente" and p.expira_en and p.expira_en <= ahora else p.estado,
            "monto_consumo_centavos": p.monto_consumo_centavos,
            "propina_centavos": p.propina_centavos,
        })
    return resultado


async def saldo_pendiente(db: AsyncSession, sesion_id: uuid.UUID) -> int:
    return (await detalle(db, sesion_id))["cuenta"]["saldo_centavos"]

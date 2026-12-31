"""Consumo y asignación: carrito compartido, platillos compartidos, rondas y cocina.

Toda escritura toma el candado de la sesión, sube su versión y deja eventos en la
misma transacción (ver sesiones.cambio).
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.dinero import pesos
from app.modelos import AplicacionPago, Comensal, Item, Mesa, MovimientoSaldo, Pago, Platillo, Porcion, PropuestaReparto, Restaurante, Ronda, SesionMesa, UsuarioStaff
from app.servicios import consumo, reparto, tiempo_real
from app.servicios.sesiones import Actor, ErrorSesion, auditar, bloquear_sesion, cambio

EDITABLE = ("abierta", "cuenta_pedida")
SIGUIENTE = {"nuevo": "preparando", "preparando": "listo", "listo": "entregado"}
ANTERIOR = {"preparando": "nuevo", "listo": "preparando"}
MAX_CANTIDAD = 50
VENTANA_TOPE = timedelta(minutes=15)


def _actor(quien: Comensal | UsuarioStaff) -> Actor:
    return Actor("staff", quien.id) if isinstance(quien, UsuarioStaff) else Actor("comensal", quien.id)


async def sesion_editable(db: AsyncSession, sesion_id: uuid.UUID, quien: Comensal | UsuarioStaff) -> SesionMesa:
    if isinstance(quien, UsuarioStaff):
        sesion = await bloquear_sesion(db, sesion_id, quien.restaurante_id)
    else:
        if quien.sesion_id != sesion_id:
            raise ErrorSesion("Únete a la mesa escaneando el QR", 403)
        sesion = await bloquear_sesion(db, sesion_id)
    if sesion.estado not in EDITABLE:
        raise ErrorSesion("La mesa no está abierta" if sesion.estado != "cerrada" else "La mesa ya está cerrada")
    return sesion


async def _comensal_de_sesion(db: AsyncSession, sesion_id: uuid.UUID, comensal_id: uuid.UUID) -> Comensal:
    c = await db.get(Comensal, comensal_id)
    if c is None or c.sesion_id != sesion_id:
        raise ErrorSesion("Ese comensal no está en esta mesa", 422)
    return c


async def item_de_sesion(db: AsyncSession, sesion: SesionMesa, item_id: uuid.UUID) -> Item:
    item = await db.get(Item, item_id)
    if item is None or item.sesion_id != sesion.id:
        raise ErrorSesion("Ese platillo no está en esta mesa", 404)
    return item


def ordenados(participantes: list[tuple[uuid.UUID, int]]) -> list[tuple[uuid.UUID, int]]:
    """Siempre en el mismo orden, para que el centavo que sobra caiga en la misma persona."""
    return sorted(participantes, key=lambda x: str(x[0]))


async def validar_participantes(db: AsyncSession, sesion: SesionMesa, participantes: list[tuple[uuid.UUID, int]]) -> dict[uuid.UUID, Comensal]:
    if not participantes:
        raise ErrorSesion("Un platillo necesita al menos una persona", 422)
    if len({c for c, _ in participantes}) != len(participantes):
        raise ErrorSesion("Hay comensales repetidos", 422)
    if any(not 1 <= partes <= 20 for _, partes in participantes):
        raise ErrorSesion("Las partes van de 1 a 20", 422)
    return {c: await _comensal_de_sesion(db, sesion.id, c) for c, _ in participantes}


async def revisar_reparto(db: AsyncSession, item: Item, participantes: list[tuple[uuid.UUID, int]]) -> dict[uuid.UUID, int]:
    """Cuánto le tocaría a cada quien, sin dejar a nadie por debajo de lo que ya pagó o está pagando."""
    if not participantes:
        return {}
    activas = await consumo.porciones_activas(db, item.id)
    por_porcion = await consumo.comprometido_por_porcion(db, [p.id for p in activas])
    comprometido = {p.comensal_id: por_porcion[p.id] for p in activas if por_porcion.get(p.id)}
    try:
        return reparto.validar_cambio_participantes(consumo.importe_item(item), ordenados(participantes), comprometido)
    except reparto.ErrorReparto as e:
        nuevas = reparto.porciones_de_item(consumo.importe_item(item), ordenados(participantes))
        quien, monto = next((c, m) for c, m in comprometido.items() if m > nuevas.get(c, 0))
        alias = (await db.get(Comensal, quien)).alias
        raise ErrorSesion(f"{alias} ya pagó o está pagando {pesos(monto)} de este platillo; no se puede repartir así", 409) from e


async def _recalcular_porciones(db: AsyncSession, item: Item, participantes: list[tuple[uuid.UUID, int]] | None = None) -> None:
    """Reparte el importe del item entre sus participantes."""
    todas = list(await db.scalars(select(Porcion).where(Porcion.item_id == item.id)))
    if participantes is None:
        participantes = [(p.comensal_id, p.partes) for p in todas if not p.retirada]
    nuevas = await revisar_reparto(db, item, participantes)
    partes = dict(participantes)
    por_comensal = {p.comensal_id: p for p in todas}
    for comensal_id, monto in nuevas.items():
        p = por_comensal.pop(comensal_id, None)
        if p is None:
            db.add(Porcion(item_id=item.id, comensal_id=comensal_id, partes=partes[comensal_id], monto_centavos=monto))
        else:
            p.partes, p.monto_centavos, p.retirada = partes[comensal_id], monto, False
    for fuera in por_comensal.values():  # no se borra: un cobro vencido o cancelado puede apuntar a ella
        fuera.monto_centavos, fuera.retirada = 0, True
    await db.flush()


async def _retirar_propuesta(db: AsyncSession, item_id: uuid.UUID) -> None:
    """El platillo cambió: lo que se había propuesto ya no corresponde."""
    await db.execute(
        update(PropuestaReparto)
        .where(PropuestaReparto.item_id == item_id, PropuestaReparto.estado == "pendiente")
        .values(estado="retirada", resuelta_en=func.now())
    )


# --- carrito -----------------------------------------------------------------


async def agregar(
    db: AsyncSession,
    sesion_id: uuid.UUID,
    quien: Comensal | UsuarioStaff,
    platillo_id: uuid.UUID,
    cantidad: int,
    notas: str = "",
    para_comensal_id: uuid.UUID | None = None,
    participantes: list[tuple[uuid.UUID, int]] | None = None,
    cliente_item_id: str | None = None,
) -> tuple[Item, bool]:
    """Agrega un platillo al carrito, ya repartido. Devuelve (item, nuevo): repetir el envío no lo duplica."""
    sesion = await sesion_editable(db, sesion_id, quien)
    if cliente_item_id:
        previo = await db.scalar(select(Item).where(Item.sesion_id == sesion.id, Item.cliente_item_id == cliente_item_id))
        if previo is not None:
            if previo.platillo_id != platillo_id:
                raise ErrorSesion("Ese envío ya se usó para otro platillo", 422)
            return previo, False
    if not 1 <= cantidad <= MAX_CANTIDAD:
        raise ErrorSesion(f"La cantidad va de 1 a {MAX_CANTIDAD}", 422)
    platillo = await db.get(Platillo, platillo_id)
    if platillo is None or platillo.restaurante_id != sesion.restaurante_id or platillo.archivado:
        raise ErrorSesion("Ese platillo no existe", 404)
    if not platillo.disponible:
        raise ErrorSesion(f"{platillo.nombre} ya no está disponible")

    if isinstance(quien, UsuarioStaff):
        if para_comensal_id is None:
            raise ErrorSesion("Elige para qué comensal es el platillo", 422)
        dueno = await _comensal_de_sesion(db, sesion.id, para_comensal_id)
    else:
        dueno = quien
    if participantes is not None:
        await validar_participantes(db, sesion, participantes)

    item = Item(
        sesion_id=sesion.id,
        platillo_id=platillo.id,
        agregado_por_comensal=dueno.id,
        agregado_por_staff=quien.id if isinstance(quien, UsuarioStaff) else None,
        nombre_snapshot=platillo.nombre,
        precio_unitario_centavos=platillo.precio_centavos,
        cantidad=cantidad,
        notas=notas.strip()[:200],
        cliente_item_id=cliente_item_id,
    )
    db.add(item)
    await db.flush()
    await _recalcular_porciones(db, item, participantes or [(dueno.id, 1)])
    await cambio(db, sesion)
    await db.commit()
    return item, True


async def editar(
    db: AsyncSession,
    sesion_id: uuid.UUID,
    quien: Comensal | UsuarioStaff,
    item_id: uuid.UUID,
    cantidad: int | None = None,
    notas: str | None = None,
) -> Item:
    sesion = await sesion_editable(db, sesion_id, quien)
    item = await item_de_sesion(db, sesion, item_id)
    if item.ronda_id is not None:
        raise ErrorSesion("Ese platillo ya se mandó a cocina")
    if cantidad is not None:
        if not 1 <= cantidad <= MAX_CANTIDAD:
            raise ErrorSesion(f"La cantidad va de 1 a {MAX_CANTIDAD}", 422)
        item.cantidad = cantidad
    if notas is not None:
        item.notas = notas.strip()[:200]
    await db.flush()
    await _recalcular_porciones(db, item)
    await cambio(db, sesion)
    await db.commit()
    return item


async def quitar(db: AsyncSession, sesion_id: uuid.UUID, quien: Comensal | UsuarioStaff, item_id: uuid.UUID) -> None:
    sesion = await sesion_editable(db, sesion_id, quien)
    item = await item_de_sesion(db, sesion, item_id)
    if item.ronda_id is not None:
        raise ErrorSesion("Ese platillo ya se mandó a cocina; pídele al mesero que lo cancele")
    await db.delete(item)
    await db.flush()
    await cambio(db, sesion)
    await db.commit()


async def compartir(
    db: AsyncSession,
    sesion_id: uuid.UUID,
    quien: Comensal | UsuarioStaff,
    item_id: uuid.UUID,
    participantes: list[tuple[uuid.UUID, int]],
) -> Item:
    """Quién comparte un platillo y en cuántas partes. Vale en el carrito y después de enviado.

    Se aplica directo: es lo que usa el mesero. Los comensales pasan por propuestas.repartir.
    """
    sesion = await sesion_editable(db, sesion_id, quien)
    item = await item_de_sesion(db, sesion, item_id)
    await validar_participantes(db, sesion, participantes)
    await aplicar_reparto(db, sesion, quien, item, participantes)
    return item


async def aplicar_reparto(db: AsyncSession, sesion: SesionMesa, quien: Comensal | UsuarioStaff, item: Item, participantes: list[tuple[uuid.UUID, int]]) -> None:
    """Con el candado de la sesión tomado y los participantes ya validados."""
    if item.cancelado:
        raise ErrorSesion("Ese platillo está cancelado")
    antes = [{"comensal_id": str(p.comensal_id), "partes": p.partes} for p in await consumo.porciones_activas(db, item.id)]
    await _recalcular_porciones(db, item, participantes)
    await _retirar_propuesta(db, item.id)
    if item.ronda_id is not None:
        auditar(db, sesion, _actor(quien), "compartir_enviado", {"item_id": str(item.id), "porciones": antes},
                {"porciones": [{"comensal_id": str(c), "partes": p} for c, p in participantes]})
    await cambio(db, sesion)
    await db.commit()


# --- rondas ------------------------------------------------------------------


async def tarjetas_cocina(db: AsyncSession, rondas: list[Ronda]) -> list[dict[str, Any]]:
    """Dos consultas sin importar cuántas rondas sean."""
    if not rondas:
        return []
    mesas = dict((await db.execute(
        select(SesionMesa.id, Mesa.numero).join(Mesa, Mesa.id == SesionMesa.mesa_id).where(SesionMesa.id.in_({r.sesion_id for r in rondas}))
    )).all())
    items: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for i in await db.scalars(select(Item).where(Item.ronda_id.in_([r.id for r in rondas])).order_by(Item.creado_en, Item.id)):
        items[i.ronda_id].append(
            {"id": str(i.id), "nombre": i.nombre_snapshot, "cantidad": i.cantidad, "notas": i.notas, "cancelado": i.cancelado}
        )
    return [
        {
            "id": str(r.id), "sesion_id": str(r.sesion_id), "mesa": mesas[r.sesion_id], "numero": r.numero, "estado": r.estado,
            "enviada_en": r.enviada_en.isoformat(), "items": items[r.id],
        }
        for r in rondas
    ]


async def tarjeta_cocina(db: AsyncSession, ronda: Ronda) -> dict[str, Any]:
    return (await tarjetas_cocina(db, [ronda]))[0]


async def enviar_ronda(db: AsyncSession, sesion_id: uuid.UUID, quien: Comensal | UsuarioStaff, version_esperada: int | None) -> Ronda:
    """Manda el carrito a cocina. Con If-Match evita que dos personas manden la misma ronda."""
    sesion = await sesion_editable(db, sesion_id, quien)
    if version_esperada is not None and version_esperada != sesion.version:
        raise ErrorSesion("La mesa cambió mientras tanto; revisa el carrito y vuelve a enviar", 412)
    restaurante = await db.get(Restaurante, sesion.restaurante_id)
    if isinstance(quien, Comensal) and not restaurante.comensal_puede_enviar:
        raise ErrorSesion("Pídele a tu mesero que envíe la ronda", 403)

    carrito = list(await db.scalars(select(Item).where(Item.sesion_id == sesion.id, Item.ronda_id.is_(None)).order_by(Item.creado_en)))
    if not carrito:
        raise ErrorSesion("El carrito está vacío", 422)
    if isinstance(quien, Comensal) and restaurante.max_unidades_ronda is not None:
        # Cuenta también lo que ya mandaron hace poco: partir el pedido en varias rondas no evita el tope.
        recientes = await db.scalar(
            select(func.coalesce(func.sum(Item.cantidad), 0))
            .join(Ronda, Ronda.id == Item.ronda_id)
            .where(Ronda.sesion_id == sesion.id, Ronda.enviada_por_comensal.is_not(None), Ronda.enviada_en > func.now() - VENTANA_TOPE)
        )
        if recientes + sum(i.cantidad for i in carrito) > restaurante.max_unidades_ronda:
            raise ErrorSesion("Es un pedido grande. Pídele a tu mesero que lo envíe a cocina.")
    agotados = list(
        await db.scalars(select(Platillo.nombre).where(Platillo.id.in_([i.platillo_id for i in carrito]), Platillo.disponible.is_(False)))
    )
    if agotados:
        raise ErrorSesion("Ya no hay: " + ", ".join(sorted(agotados)) + ". Quítalos del carrito para enviar.")

    numero = (await db.scalar(select(func.max(Ronda.numero)).where(Ronda.sesion_id == sesion.id)) or 0) + 1
    ronda = Ronda(
        restaurante_id=sesion.restaurante_id,
        sesion_id=sesion.id,
        numero=numero,
        estado="nuevo",
        enviada_por_comensal=quien.id if isinstance(quien, Comensal) else None,
        enviada_por_staff=quien.id if isinstance(quien, UsuarioStaff) else None,
    )
    db.add(ronda)
    await db.flush()
    for item in carrito:
        item.ronda_id = ronda.id
    if sesion.estado == "cuenta_pedida":
        sesion.estado = "abierta"  # pidieron algo más
    await db.flush()
    await db.refresh(ronda)
    auditar(db, sesion, _actor(quien), "enviar_ronda", None, {"ronda": numero, "items": len(carrito)})
    tiempo_real.publicar(db, sesion.restaurante_id, tiempo_real.canal_cocina(sesion.restaurante_id), "ronda.nueva", await tarjeta_cocina(db, ronda))
    await cambio(db, sesion)
    await db.commit()
    return ronda


async def cambiar_estado_ronda(db: AsyncSession, staff: UsuarioStaff, ronda_id: uuid.UUID, estado: str) -> Ronda:
    """Cocina avanza (o regresa un paso) la tarjeta; el mesero marca entregado."""
    ronda = await db.scalar(select(Ronda).where(Ronda.id == ronda_id, Ronda.restaurante_id == staff.restaurante_id))
    if ronda is None:
        raise ErrorSesion("Esa ronda no existe", 404)
    sesion = await bloquear_sesion(db, ronda.sesion_id, staff.restaurante_id)
    await db.refresh(ronda, with_for_update=True)
    # Si cancelaron todo lo que llevaba no hay nada que preparar ni entregar: cocina la quita del tablero.
    vacia = estado == "entregado" and not await db.scalar(
        select(Item.id).where(Item.ronda_id == ronda.id, Item.cancelado.is_(False)).limit(1)
    )
    if not vacia and estado not in (SIGUIENTE.get(ronda.estado), ANTERIOR.get(ronda.estado)):
        raise ErrorSesion(f"No se puede pasar de {ronda.estado} a {estado}")
    if estado == "entregado" and staff.rol == "cocina" and not vacia:
        raise ErrorSesion("El mesero marca la entrega", 403)
    ronda.estado = estado
    ronda.estado_cambiado_en = datetime.now(timezone.utc)
    await db.flush()
    tiempo_real.publicar(
        db, staff.restaurante_id, tiempo_real.canal_cocina(staff.restaurante_id), "ronda.actualizada", {"id": str(ronda.id), "estado": estado}
    )
    await cambio(db, sesion)
    await db.commit()
    return ronda


async def cancelar_item(db: AsyncSession, staff: UsuarioStaff, item_id: uuid.UUID, motivo: str) -> Item:
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorSesion("Escribe el motivo de la cancelación", 422)
    item = await db.get(Item, item_id)
    if item is None:
        raise ErrorSesion("Ese platillo no existe", 404)
    sesion = await bloquear_sesion(db, item.sesion_id, staff.restaurante_id)
    await db.refresh(item, with_for_update=True)
    if item.ronda_id is None:
        raise ErrorSesion("Ese platillo sigue en el carrito; se quita, no se cancela", 422)
    if item.cancelado:
        raise ErrorSesion("Ese platillo ya estaba cancelado")
    porciones = list(await db.scalars(select(Porcion).where(Porcion.item_id == item.id)))
    # Lo ya pagado regresa como saldo a favor de quien lo pagó, en proporción a lo que aplicó.
    # La propina no se toca: solo el dueño la devuelve con un ajuste explícito.
    # Un cobro todavía pendiente sobre este platillo, si se paga, cae en la regla de pago tardío.
    pagado_por = await db.execute(
        select(Pago.pagador_id, Porcion.comensal_id, func.sum(AplicacionPago.monto_centavos))
        .join(AplicacionPago, AplicacionPago.pago_id == Pago.id)
        .join(Porcion, Porcion.id == AplicacionPago.porcion_id)
        .where(Porcion.item_id == item.id, Pago.estado == "pagado")
        .group_by(Pago.pagador_id, Porcion.comensal_id)
    )
    devuelto: dict[uuid.UUID, int] = {}
    for pagador_id, comensal_id, total in pagado_por:
        quien = pagador_id or comensal_id
        devuelto[quien] = devuelto.get(quien, 0) + int(total)
    for comensal_id, monto in devuelto.items():
        db.add(MovimientoSaldo(
            restaurante_id=sesion.restaurante_id, sesion_id=sesion.id, comensal_id=comensal_id, tipo="cancelacion",
            monto_centavos=monto, item_id=item.id, staff_id=staff.id, motivo=motivo,
        ))
    item.cancelado = True
    item.cancelado_por_staff = staff.id
    item.motivo_cancelacion = motivo
    for p in porciones:
        p.monto_centavos = 0
    await _retirar_propuesta(db, item.id)
    await db.flush()
    auditar(db, sesion, Actor("staff", staff.id), "cancelar_item", {"item_id": str(item.id), "nombre": item.nombre_snapshot},
            {"motivo": motivo, "saldo_a_favor": {str(k): v for k, v in devuelto.items()}})
    tiempo_real.publicar(
        db, staff.restaurante_id, tiempo_real.canal_cocina(staff.restaurante_id), "item.cancelado", {"ronda_id": str(item.ronda_id), "item_id": str(item.id)}
    )
    await cambio(db, sesion)
    await db.commit()
    return item


# --- cocina ------------------------------------------------------------------


async def tablero(db: AsyncSession, restaurante_id: uuid.UUID) -> list[dict[str, Any]]:
    rondas = await db.scalars(
        select(Ronda)
        .where(Ronda.restaurante_id == restaurante_id, Ronda.estado.in_(("nuevo", "preparando", "listo")))
        .order_by(Ronda.enviada_en, Ronda.numero)
    )
    return await tarjetas_cocina(db, list(rondas))


async def disponibilidad(db: AsyncSession, staff: UsuarioStaff, platillo_id: uuid.UUID, disponible: bool) -> Platillo:
    platillo = await db.scalar(
        select(Platillo).where(Platillo.id == platillo_id, Platillo.restaurante_id == staff.restaurante_id).with_for_update()
    )
    if platillo is None:
        raise ErrorSesion("Ese platillo no existe", 404)
    if platillo.disponible != disponible:
        platillo.disponible = disponible
        tiempo_real.publicar(
            db, staff.restaurante_id, tiempo_real.canal_menu(staff.restaurante_id), "menu.disponibilidad", {"platillo_id": str(platillo.id), "disponible": disponible}
        )
    await db.commit()
    return platillo

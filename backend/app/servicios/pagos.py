"""Reservas y aplicaciones de pagos, siempre bajo el candado de la sesión.

Aquí se decide qué porciones aparta un cobro, cómo se confirma y qué pasa con el dinero
que llega tarde. No habla con pey: eso lo hace la capa de cobros (paso 4), que llama a
estas funciones antes y después de la llamada externa.

Reglas (diseño v2, 3.3):
1. Una aplicación confirmada nunca se modifica.
2. Lo pagado tiene prioridad sobre cualquier reserva nueva.
3. Las reservas vigentes de otros se respetan.
4. Un pago tardío solo toma lo disponible, con prioridad a las porciones del beneficiario.
5. Lo que no se aplica es saldo a favor del pagador.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.dinero import pesos
from app.modelos import AplicacionPago, Comensal, Item, MovimientoSaldo, Pago, Porcion, SesionMesa, SolicitudCobro
from app.servicios import consumo, division, reparto
from app.servicios.sesiones import Actor, ErrorSesion, auditar, bloquear_sesion

MONTO_MAX = 10_000_000  # $100,000 en centavos: ninguna cuenta de mesa llega ahí
ACTIVOS = ("creando_cobro", "pendiente")
# A dónde puede ir un cobro que no se pagó (pagado va por confirmar()).
LIBERABLES = {"creando_cobro": ("fallido",), "pendiente": ("expirado", "cancelado", "en_revision")}


class ErrorPago(ErrorSesion):
    """Error de pago con su código HTTP (409 conflicto, 422 solicitud inválida)."""


@dataclass(frozen=True)
class Solicitud:
    """Lo que pide quien paga. El monto a cobrar nunca viene del frontend: se recalcula aquí."""

    metodo: str
    opcion: str
    pagador_id: uuid.UUID | None
    beneficiario_id: uuid.UUID | None = None
    monto: int | None = None
    personas: int | None = None
    propina_porcentaje: int | None = None
    propina_monto: int | None = None
    canal: str = "qr"

    def huella(self, referencia: str | None = None) -> str:
        datos = {k: (str(v) if isinstance(v, uuid.UUID) else v) for k, v in asdict(self).items()}
        if self.canal == "qr":
            del datos["canal"]  # igual que antes de que hubiera otro canal
        if referencia:
            datos["referencia"] = referencia
        return hashlib.sha256(json.dumps(datos, sort_keys=True).encode()).hexdigest()


async def porciones_pagables(db: AsyncSession, sesion_id: uuid.UUID, excluir_pago: uuid.UUID | None = None) -> list[reparto.Porcion]:
    """Porciones de lo ya enviado a cocina y no cancelado, con lo aplicado y reservado por otros pagos."""
    filas = list(
        await db.execute(
            select(Porcion.id, Porcion.item_id, Porcion.comensal_id, Porcion.monto_centavos)
            .join(Item, Item.id == Porcion.item_id)
            .where(Item.sesion_id == sesion_id, Item.ronda_id.is_not(None), Item.cancelado.is_(False), Porcion.retirada.is_(False))
            .order_by(Item.creado_en, Item.id, Porcion.comensal_id)
        )
    )
    comprometido = await consumo.aplicado_y_reservado(db, [f.id for f in filas], excluir_pago=excluir_pago)
    resultado = []
    for f in filas:
        aplicado, reservado = comprometido.get(f.id, (0, 0))
        # Si una porción cambió después de pagarse, lo comprometido puede pasar del monto.
        # Se recorta para que no quede nada disponible; revisar_invariantes lo reporta.
        aplicado = min(aplicado, f.monto_centavos)
        reservado = min(reservado, f.monto_centavos - aplicado)
        resultado.append(reparto.Porcion(f.id, f.item_id, f.comensal_id, f.monto_centavos, aplicado, reservado))
    return resultado


async def reservar(
    db: AsyncSession,
    sesion_id: uuid.UUID,
    solicitud: Solicitud,
    actor: Actor,
    *,
    idempotency_key: str | None = None,
    operacion_id: str | None = None,
    referencia: str | None = None,
    restaurante_id: uuid.UUID | None = None,
) -> tuple[Pago, bool]:
    """Crea un pago con sus aplicaciones. Devuelve (pago, nuevo).

    CoDi nace en `creando_cobro` (aparta porciones mientras se pide el QR); efectivo,
    terminal, transferencia y saldo nacen `pagado`. La misma llave (u operación del mesero) con la misma
    solicitud regresa el mismo pago; con otra solicitud es 422.
    """
    sesion = await bloquear_sesion(db, sesion_id, restaurante_id)
    referencia = (referencia or "").strip() or None
    huella = solicitud.huella(referencia)
    if idempotency_key:
        previo = await db.scalar(select(Pago).where(Pago.restaurante_id == sesion.restaurante_id, Pago.idempotency_key == idempotency_key))
        if previo is not None:
            if previo.idempotency_hash != huella or previo.sesion_id != sesion.id:
                raise ErrorPago("Esa llave ya se usó con otra solicitud", 422)
            return previo, False
    if operacion_id:
        previo = await db.scalar(select(Pago).where(Pago.restaurante_id == sesion.restaurante_id, Pago.operacion_id == operacion_id))
        if previo is not None:
            if previo.sesion_id != sesion.id or not _misma_operacion(previo, solicitud, huella):
                raise ErrorPago("Ese registro ya se usó para otro cobro; revisa la cuenta y vuelve a cobrar", 422)
            return previo, False
    if solicitud.metodo == "codi" and not idempotency_key:
        raise ErrorPago("Un cobro CoDi necesita Idempotency-Key", 422)
    if solicitud.metodo != "codi" and not operacion_id:
        raise ErrorPago("Un pago registrado por el mesero necesita operacion_id", 422)
    if solicitud.metodo == "terminal" and not referencia:
        raise ErrorPago("Escribe el folio del voucher de la terminal", 422)
    if solicitud.metodo == "spei" and not referencia:
        raise ErrorPago("Escribe la clave de rastreo o el folio de la transferencia", 422)
    if solicitud.metodo == "saldo" and (solicitud.propina_porcentaje or solicitud.propina_monto):
        raise ErrorPago("La propina no se paga con saldo a favor", 422)
    if sesion.estado == "cerrada":
        raise ErrorPago("La cuenta de esta mesa ya está cerrada")
    await _validar_comensales(db, sesion.id, solicitud)
    if solicitud.metodo == "codi" and solicitud.pagador_id is not None:
        activo = await db.scalar(
            select(Pago.id).where(Pago.sesion_id == sesion.id, Pago.pagador_id == solicitud.pagador_id, Pago.estado.in_(ACTIVOS))
        )
        if activo is not None:
            raise ErrorPago("Ya tienes un cobro en curso; cancélalo o espera a que venza")

    personas, division_id = solicitud.personas, None
    if solicitud.opcion == "dividir":
        personas, division_id = await division.partes_libres(db, sesion, personas, crear_como=actor)
    porciones = await porciones_pagables(db, sesion.id)
    try:
        plan = reparto.planear_pago(
            porciones,
            solicitud.beneficiario_id or solicitud.pagador_id,
            solicitud.opcion,
            monto=solicitud.monto,
            personas=personas,
            propina_porcentaje=solicitud.propina_porcentaje,
            propina_monto=solicitud.propina_monto,
        )
    except reparto.ErrorReparto as e:
        raise ErrorPago(str(e)) from e
    if solicitud.metodo == "saldo":
        disponible = await saldo_a_favor(db, sesion.id, solicitud.pagador_id)
        if plan.consumo > disponible:
            raise ErrorPago(f"El saldo a favor es de {pesos(disponible)} y no alcanza para {pesos(plan.consumo)}")

    manual = solicitud.metodo != "codi"
    pago = Pago(
        restaurante_id=sesion.restaurante_id,
        sesion_id=sesion.id,
        pagador_id=solicitud.pagador_id,
        beneficiario_id=solicitud.beneficiario_id,
        metodo=solicitud.metodo,
        canal=solicitud.canal,
        opcion=solicitud.opcion,
        division_id=division_id,
        monto_consumo_centavos=plan.consumo,
        propina_centavos=plan.propina,
        total_centavos=plan.total,
        sobrante_centavos=0,
        estado="pagado" if manual else "creando_cobro",
        idempotency_key=idempotency_key,
        idempotency_hash=huella,
        operacion_id=operacion_id,
        referencia=referencia,
        registrado_por_staff=actor.id if actor.tipo == "staff" else None,
        pagado_en=datetime.now(timezone.utc) if manual else None,
    )
    db.add(pago)
    await db.flush()
    db.add_all(AplicacionPago(pago_id=pago.id, porcion_id=pid, monto_centavos=m) for pid, m in plan.aplicaciones.items())
    if solicitud.metodo == "saldo":
        # Misma transacción que el pago: o se usan los dos, o ninguno. El trigger diferido
        # revisa al hacer commit que el saldo no quede negativo aunque haya dos usos a la vez.
        db.add(
            MovimientoSaldo(
                restaurante_id=sesion.restaurante_id,
                sesion_id=sesion.id,
                comensal_id=solicitud.pagador_id,
                tipo="uso",
                monto_centavos=-plan.consumo,
                pago_id=pago.id,
                staff_id=actor.id if actor.tipo == "staff" else None,
            )
        )
    elif solicitud.pagador_id is not None:
        # Si había avisado que quería pagar en la mesa, este pago lo atiende (o lo reemplaza, si es CoDi).
        await db.execute(
            update(SolicitudCobro)
            .where(SolicitudCobro.sesion_id == sesion.id, SolicitudCobro.comensal_id == solicitud.pagador_id, SolicitudCobro.estado == "abierta")
            .values(estado="cobrada" if manual else "cancelada", pago_id=pago.id if manual else None, atendida_en=func.now())
        )
    await db.flush()
    auditar(db, sesion, actor, "pago.creado", despues={"pago_id": str(pago.id), "estado": pago.estado, "total": pago.total_centavos})
    return pago, True


async def ya_pedido(db: AsyncSession, restaurante_id: uuid.UUID, idempotency_key: str) -> bool:
    return bool(await db.scalar(select(Pago.id).where(Pago.restaurante_id == restaurante_id, Pago.idempotency_key == idempotency_key)))


def _misma_operacion(previo: Pago, solicitud: Solicitud, huella: str) -> bool:
    if previo.idempotency_hash is not None:
        return previo.idempotency_hash == huella
    # Cobros anteriores a que se guardara la huella: se compara lo que sí quedó en la fila.
    return (previo.metodo, previo.opcion, previo.pagador_id, previo.beneficiario_id) == (
        solicitud.metodo, solicitud.opcion, solicitud.pagador_id, solicitud.beneficiario_id
    )


async def _validar_comensales(db: AsyncSession, sesion_id: uuid.UUID, solicitud: Solicitud) -> None:
    ids = {c for c in (solicitud.pagador_id, solicitud.beneficiario_id) if c is not None}
    if solicitud.metodo == "saldo" and solicitud.pagador_id is None:
        raise ErrorPago("Para pagar con saldo hay que decir de quién es el saldo", 422)
    if ids:
        encontrados = set(await db.scalars(select(Comensal.id).where(Comensal.sesion_id == sesion_id, Comensal.id.in_(ids))))
        if encontrados != ids:
            raise ErrorPago("Esa persona no está en esta mesa", 422)


async def bloquear_pago(db: AsyncSession, pago_id: uuid.UUID) -> tuple[SesionMesa, Pago]:
    sesion_id = await db.scalar(select(Pago.sesion_id).where(Pago.id == pago_id))
    if sesion_id is None:
        raise ErrorPago("Ese pago no existe", 404)
    sesion = await bloquear_sesion(db, sesion_id)  # siempre sesión antes que pago: mismo orden, sin interbloqueos
    pago = await db.scalar(select(Pago).where(Pago.id == pago_id).with_for_update().execution_options(populate_existing=True))
    return sesion, pago


async def cobro_creado(db: AsyncSession, pago_id: uuid.UUID, *, pey_cobro_id: str, qr_string: str | None, qr_image: str | None, vigencia_s: int) -> Pago:
    """pey aceptó el cobro: creando_cobro → pendiente."""
    _, pago = await bloquear_pago(db, pago_id)
    if pago.estado != "creando_cobro":
        raise ErrorPago(f"El pago está {pago.estado}, no esperando su cobro")
    pago.estado = "pendiente"
    pago.pey_cobro_id = pey_cobro_id
    pago.qr_string = qr_string
    pago.qr_image = qr_image
    pago.expira_en = datetime.now(timezone.utc) + timedelta(seconds=vigencia_s)
    await db.flush()
    return pago


async def liberar(db: AsyncSession, pago_id: uuid.UUID, estado: str, motivo: str, actor: Actor) -> Pago:
    """Suelta la reserva de un cobro que no se pagó (fallido, expirado, cancelado o en revisión).

    Las aplicaciones se quedan como historia; dejan de contar porque el estado ya no es vigente.
    """
    sesion, pago = await bloquear_pago(db, pago_id)
    if estado not in LIBERABLES.get(pago.estado, ()):
        raise ErrorPago(f"Un pago {pago.estado} no puede pasar a {estado}")
    antes = pago.estado
    pago.estado = estado
    pago.motivo = motivo
    await db.flush()
    auditar(db, sesion, actor, f"pago.{estado}", antes={"estado": antes}, despues={"pago_id": str(pago.id), "motivo": motivo})
    return pago


async def confirmar(db: AsyncSession, pago_id: uuid.UUID, actor: Actor, *, pey_transaccion_id: str | None = None, clave_rastreo: str | None = None) -> Pago:
    """Entró el dinero del pago. Idempotente: el mismo pago ya pagado se regresa tal cual.
    Con otra transacción es un error, porque sería dinero distinto y no debe perderse.

    Si su reserva sigue en pie se confirma con las mismas aplicaciones. Si no (venció, se
    canceló, falló o alguien más tomó parte de sus porciones), entra la regla de pago tardío.
    """
    sesion, pago = await bloquear_pago(db, pago_id)
    if pago.estado == "pagado":
        if pey_transaccion_id and pago.pey_transaccion_id != pey_transaccion_id:
            raise ErrorPago("Este pago ya se registró con otra transacción")
        return pago
    if pago.estado == "en_revision":
        raise ErrorPago("Este pago está en revisión; lo resuelve el dueño")

    originales = {
        a.porcion_id: a.monto_centavos
        for a in await db.scalars(select(AplicacionPago).where(AplicacionPago.pago_id == pago.id))
    }
    porciones = await porciones_pagables(db, sesion.id, excluir_pago=pago.id)
    aplicadas, _ = reparto.aplicar_pago_tardio(porciones, originales, pago.beneficiario_id or pago.pagador_id)
    # Lo que ya no se puede cubrir (porción tomada, cancelada o borrada) es sobrante.
    sobrante = pago.monto_consumo_centavos - sum(aplicadas.values())
    tardio = aplicadas != originales
    if tardio:
        await db.execute(delete(AplicacionPago).where(AplicacionPago.pago_id == pago.id))
        db.add_all(AplicacionPago(pago_id=pago.id, porcion_id=pid, monto_centavos=m) for pid, m in aplicadas.items())
        await db.flush()

    antes = pago.estado
    pago.estado = "pagado"
    pago.sobrante_centavos = sobrante
    pago.pagado_en = datetime.now(timezone.utc)
    if pey_transaccion_id:
        pago.pey_transaccion_id = pey_transaccion_id
    if clave_rastreo:
        pago.clave_rastreo = clave_rastreo
    await db.flush()

    if sobrante:
        if pago.pagador_id is None:
            raise ErrorPago("Sobró dinero de un pago sin pagador; necesita revisión del dueño")
        db.add(
            MovimientoSaldo(
                restaurante_id=pago.restaurante_id,
                sesion_id=sesion.id,
                comensal_id=pago.pagador_id,
                tipo="excedente_pago",
                monto_centavos=sobrante,
                pago_id=pago.id,
            )
        )
    cerrada = sesion.estado == "cerrada"
    if cerrada:
        sesion.requiere_ajuste = True  # el dueño lo revisa; la mesa no se reabre sola
    await db.flush()
    auditar(
        db, sesion, actor, "pago.confirmado",
        antes={"estado": antes},
        despues={"pago_id": str(pago.id), "tardio": tardio, "sobrante": sobrante, "requiere_ajuste": cerrada},
    )
    return pago


async def saldo_a_favor(db: AsyncSession, sesion_id: uuid.UUID, comensal_id: uuid.UUID) -> int:
    total = await db.scalar(
        select(func.coalesce(func.sum(MovimientoSaldo.monto_centavos), 0)).where(
            MovimientoSaldo.sesion_id == sesion_id, MovimientoSaldo.comensal_id == comensal_id
        )
    )
    return int(total)


async def revisar_invariantes(db: AsyncSession, sesion_id: uuid.UUID) -> list[str]:
    """Lo que nunca debe pasar. Lo usan las pruebas al final de cada caso y la vigilancia una vez al día."""
    errores: list[str] = []
    filas = list(
        await db.execute(
            select(Porcion.id, Porcion.monto_centavos)
            .join(Item, Item.id == Porcion.item_id)
            .where(Item.sesion_id == sesion_id, Item.cancelado.is_(False))
        )
    )
    comprometido = await consumo.aplicado_y_reservado(db, [f.id for f in filas])
    for f in filas:
        a, r = comprometido.get(f.id, (0, 0))
        if a + r > f.monto_centavos:
            errores.append(f"porción {f.id}: comprometido {a + r} > monto {f.monto_centavos}")
    pagos = list(await db.scalars(select(Pago).where(Pago.sesion_id == sesion_id)))
    for pago in pagos:
        aplicado = int(
            await db.scalar(select(func.coalesce(func.sum(AplicacionPago.monto_centavos), 0)).where(AplicacionPago.pago_id == pago.id))
        )
        if aplicado + pago.sobrante_centavos != pago.monto_consumo_centavos:
            errores.append(f"pago {pago.id} no cuadra")
    for c in {p.pagador_id for p in pagos if p.pagador_id}:
        if await saldo_a_favor(db, sesion_id, c) < 0:
            errores.append(f"saldo negativo del comensal {c}")
    return errores


def resumen(pago: Pago, con_qr: bool = False) -> dict[str, Any]:
    datos = {
        "id": str(pago.id),
        "folio": pago.folio,
        "estado": pago.estado,
        "metodo": pago.metodo,
        "canal": pago.canal,
        "monto_consumo_centavos": pago.monto_consumo_centavos,
        "propina_centavos": pago.propina_centavos,
        "total_centavos": pago.total_centavos,
        "sobrante_centavos": pago.sobrante_centavos,
        "expira_en": pago.expira_en.isoformat() if pago.expira_en else None,
        "pagado_en": pago.pagado_en.isoformat() if pago.pagado_en else None,
        "motivo": pago.motivo,
    }
    if con_qr and pago.estado == "pendiente":  # el QR solo lo ve quien paga
        datos["qr_string"] = pago.qr_string
        datos["qr_image"] = pago.qr_image
    return datos


async def devolver(
    db: AsyncSession, staff_id: uuid.UUID, restaurante_id: uuid.UUID, sesion_id: uuid.UUID,
    comensal_id: uuid.UUID, monto: int, referencia: str, motivo: str,
) -> MovimientoSaldo:
    """Devolución de saldo a favor. Solo el dueño (lo revisa la ruta). Referencia única por restaurante."""
    sesion = await bloquear_sesion(db, sesion_id, restaurante_id)
    referencia, motivo = referencia.strip(), motivo.strip()
    if monto <= 0 or not referencia or not motivo:
        raise ErrorPago("La devolución necesita monto, referencia y motivo", 422)
    previa = await db.scalar(
        select(MovimientoSaldo).where(
            MovimientoSaldo.restaurante_id == restaurante_id, MovimientoSaldo.tipo == "devolucion", MovimientoSaldo.referencia == referencia
        )
    )
    if previa is not None:
        if previa.sesion_id == sesion.id and previa.comensal_id == comensal_id and previa.monto_centavos == -monto:
            return previa  # el mismo envío repetido
        raise ErrorPago("Esa referencia ya se usó en otra devolución", 422)
    disponible = await saldo_a_favor(db, sesion.id, comensal_id)
    if monto > disponible:
        raise ErrorPago(f"Solo hay {pesos(disponible)} de saldo a favor para devolver")
    mov = MovimientoSaldo(
        restaurante_id=restaurante_id, sesion_id=sesion.id, comensal_id=comensal_id, tipo="devolucion",
        monto_centavos=-monto, referencia=referencia, motivo=motivo, staff_id=staff_id,
    )
    db.add(mov)
    await db.flush()
    auditar(db, sesion, Actor("staff", staff_id), "saldo.devolucion", despues={"comensal_id": str(comensal_id), "monto": monto, "referencia": referencia})
    return mov


async def conservar_credito(db: AsyncSession, staff_id: uuid.UUID, restaurante_id: uuid.UUID, sesion_id: uuid.UUID, motivo: str) -> dict[str, int]:
    """El dueño autoriza que el saldo a favor se quede como crédito; con esto la mesa ya se puede cerrar."""
    sesion = await bloquear_sesion(db, sesion_id, restaurante_id)
    motivo = motivo.strip()
    if not motivo:
        raise ErrorPago("Escribe el motivo para conservar el crédito", 422)
    saldos = await consumo.saldos_a_favor(db, sesion.id)
    if not any(v > 0 for v in saldos.values()):
        raise ErrorPago("Esta mesa no tiene saldo a favor")
    auditar(db, sesion, Actor("staff", staff_id), "credito.conservado", despues={"saldos": saldos, "motivo": motivo})
    return saldos

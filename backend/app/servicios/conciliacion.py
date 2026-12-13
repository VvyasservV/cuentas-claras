"""Webhook de pey, barrido de cobros vencidos y bandeja del dueño (diseño v2, 3.2 y 3.4).

pey es la fuente de verdad del dinero: nada se aplica sin consultar GET /transaction.
Lo que no cuadra no se aplica solo: queda `en_revision` (pago identificado) o en
`incidencia_cobro` (dinero sin pago nuestro) hasta que el dueño lo resuelva con evidencia.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modelos import Comensal, IncidenciaCobro, Mesa, MovimientoSaldo, Pago, Restaurante, SesionMesa, WebhookRecibido
from app.servicios import pagos, sesiones
from app.servicios.cobros import FabricaPey, _avisar, _cerrar
from app.servicios.consumo import MARGEN_CREANDO
from app.servicios.pagos import ErrorPago
from app.servicios.pey import PeyError, a_centavos

log = logging.getLogger("cuentas.conciliacion")

EVENTOS_PAGO = ("codi.qr.payment_received", "codi.pn.payment_received")
SISTEMA = sesiones.Actor("sistema")
ERRORES_PEY = (PeyError, httpx.TimeoutException, httpx.TransportError)


class PeyNoConfirma(Exception):
    """pey no respondió o la transacción aún no está pagada: el webhook regresa 503 y pey reintenta."""


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _metadata_externa(tx: dict[str, Any]) -> dict[str, Any]:
    meta = tx.get("metadata") or {}
    return meta.get("externalMetadata") or meta


async def _buscar_pago(db: AsyncSession, restaurante_id: uuid.UUID, tx: dict[str, Any], codi_id: str | None) -> Pago | None:
    """Empareja por el IDC del QR o por el pago_id que mandamos en la metadata. Solo del mismo restaurante."""
    candidatos = [c for c in (codi_id, tx.get("payableId")) if c]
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


async def _incidencia(db: AsyncSession, restaurante_id: uuid.UUID, tx: dict[str, Any], codi_id: str | None, sesion_id: uuid.UUID | None = None) -> None:
    await db.execute(
        insert(IncidenciaCobro)
        .values(
            id=uuid.uuid4(),
            restaurante_id=restaurante_id,
            transaccion_id=str(tx["id"]),
            pey_cobro_id=codi_id,
            monto_centavos=a_centavos(tx.get("amount", 0)),
            moneda=tx.get("currency"),
            payload=tx,
            estado="abierta",
            sesion_id=sesion_id,
        )
        .on_conflict_do_nothing(index_elements=["transaccion_id"])
    )


async def aplicar_transaccion(db: AsyncSession, restaurante_id: uuid.UUID, tx: dict[str, Any], codi_id: str | None) -> str:
    """Aplica una transacción PAID ya verificada con pey. Idempotente por transactionId."""
    tx_id = str(tx["id"])
    if await db.scalar(select(Pago.id).where(Pago.pey_transaccion_id == tx_id)):
        return "duplicado"
    if await db.scalar(select(IncidenciaCobro.id).where(IncidenciaCobro.transaccion_id == tx_id)):
        return "duplicado"
    pago = await _buscar_pago(db, restaurante_id, tx, codi_id)
    if pago is None:
        await _incidencia(db, restaurante_id, tx, codi_id)
        return "incidencia"
    if pago.estado in ("pagado", "en_revision"):
        # Otra transacción para un pago ya resuelto (lo pagaron dos veces): dinero sin pago.
        await _incidencia(db, restaurante_id, tx, codi_id, pago.sesion_id)
        return "incidencia"
    monto_ok = a_centavos(tx.get("amount", 0)) == pago.total_centavos and (tx.get("currency") or "MXN") == "MXN"
    if not monto_ok:
        if pago.estado == "pendiente":
            await pagos.liberar(db, pago.id, "en_revision", f"pey reporta {tx.get('amount')} {tx.get('currency')}, no el monto del pago", SISTEMA)
            pago.pey_transaccion_id = tx_id
            pago.resolucion = {"transaccion": tx}
            await db.flush()
            await _avisar(db, pago.sesion_id)
            return "en_revision"
        await _incidencia(db, restaurante_id, tx, codi_id, pago.sesion_id)
        return "incidencia"
    meta = tx.get("metadata") or {}
    await pagos.confirmar(db, pago.id, SISTEMA, pey_transaccion_id=tx_id, clave_rastreo=meta.get("trackingKey"))
    await _avisar(db, pago.sesion_id)
    return "pagado"


async def procesar_webhook(
    fabrica: async_sessionmaker[AsyncSession],
    pey_de: FabricaPey,
    restaurante_id: uuid.UUID,
    evento_id: str,
    evento: dict[str, Any],
) -> str:
    tipo = str(evento.get("type", ""))
    async with fabrica() as db:
        await db.execute(
            insert(WebhookRecibido)
            .values(id=uuid.uuid4(), restaurante_id=restaurante_id, evento_id=evento_id, tipo=tipo[:60], payload=evento)
            .on_conflict_do_nothing(index_elements=["evento_id"])
        )
        await db.commit()
        registro = await db.scalar(select(WebhookRecibido).where(WebhookRecibido.evento_id == evento_id))
        if registro.restaurante_id != restaurante_id:
            return "evento de otro restaurante"
        if registro.procesado_en is not None:
            return "duplicado"
        if tipo not in EVENTOS_PAGO or not evento.get("transactionId"):
            registro.procesado_en, registro.resultado = _ahora(), "ignorado"
            await db.commit()
            return "ignorado"
        cliente = pey_de(await db.get(Restaurante, restaurante_id))

    # Nunca se confía en el cuerpo del webhook: se consulta la transacción a pey.
    try:
        tx = await cliente.transaccion(str(evento["transactionId"]))
    except ERRORES_PEY as e:
        raise PeyNoConfirma(str(e)) from e
    finally:
        await _cerrar(cliente)
    if str(tx.get("status", "")).upper() != "PAID":
        raise PeyNoConfirma(f"la transacción está {tx.get('status')}")

    async with fabrica() as db:
        registro = await db.scalar(select(WebhookRecibido).where(WebhookRecibido.evento_id == evento_id).with_for_update())
        if registro.procesado_en is not None:  # otro reintento le ganó
            return "duplicado"
        resultado = await aplicar_transaccion(db, restaurante_id, tx, evento.get("codiQrId"))
        registro.procesado_en, registro.resultado = _ahora(), resultado
        await db.commit()
    log.info("webhook %s: %s", evento_id, resultado)
    return resultado


async def barrer(fabrica: async_sessionmaker[AsyncSession], pey_de: FabricaPey) -> dict[str, int]:
    """Se corre cada minuto. Es la conciliación principal; leer una sesión nunca llama a pey."""
    cuenta = {"atorados": 0, "expirados": 0, "pagados": 0, "sin_respuesta": 0}
    ahora = _ahora()
    async with fabrica() as db:
        atorados = list(await db.scalars(select(Pago.id).where(Pago.estado == "creando_cobro", Pago.creado_en < ahora - MARGEN_CREANDO)))
        vencidos = list(await db.execute(select(Pago.id, Pago.restaurante_id, Pago.pey_cobro_id).where(Pago.estado == "pendiente", Pago.expira_en < ahora)))

    # El servidor se cayó a media llamada a pey: el QR nunca llegó a nadie.
    for pago_id in atorados:
        async with fabrica() as db:
            try:
                pago = await pagos.liberar(db, pago_id, "fallido", "el servidor no terminó de pedir el QR", SISTEMA)
                await _avisar(db, pago.sesion_id)
                await db.commit()
                cuenta["atorados"] += 1
            except ErrorPago:
                await db.rollback()  # otro proceso ya lo resolvió

    # QR vencido: antes de marcarlo expirado se pregunta a pey si alguien lo pagó.
    for pago_id, restaurante_id, idc in vencidos:
        async with fabrica() as db:
            cliente = pey_de(await db.get(Restaurante, restaurante_id))
        try:
            transacciones = await cliente.transacciones_qr(idc)
        except ERRORES_PEY as e:
            log.warning("barrido: no se pudo consultar %s: %s", pago_id, e)
            async with fabrica() as db:
                pago = await db.get(Pago, pago_id)
                pago.revisado_en = _ahora()
                await db.commit()
            cuenta["sin_respuesta"] += 1
            continue
        finally:
            await _cerrar(cliente)
        pagadas = [t for t in transacciones if str(t.get("status", "")).upper() == "PAID"]
        async with fabrica() as db:
            if pagadas:
                for tx in pagadas:
                    await aplicar_transaccion(db, restaurante_id, tx, idc)
                cuenta["pagados"] += 1
            else:
                try:
                    pago = await pagos.liberar(db, pago_id, "expirado", "venció sin pago", SISTEMA)
                except ErrorPago:
                    await db.rollback()
                    continue
                pago.revisado_en = _ahora()
                await _avisar(db, pago.sesion_id)
                cuenta["expirados"] += 1
            await db.commit()
    return cuenta


async def ciclo_barrido(fabrica_fn, pey_de: FabricaPey, cada_s: int) -> None:
    """Tarea de fondo del servidor. Un error en una vuelta no detiene las siguientes."""
    while True:
        await asyncio.sleep(cada_s)
        try:
            resultado = await barrer(fabrica_fn(), pey_de)
            if any(resultado.values()):
                log.info("barrido: %s", resultado)
        except Exception:  # noqa: BLE001 - se registra y se reintenta en la siguiente vuelta
            log.exception("barrido falló")


# --- Bandeja del dueño ---------------------------------------------------------------------------


async def bandeja(db: AsyncSession, restaurante_id: uuid.UUID) -> dict[str, list[dict[str, Any]]]:
    revision = await db.scalars(select(Pago).where(Pago.restaurante_id == restaurante_id, Pago.estado == "en_revision").order_by(Pago.creado_en))
    incidencias = await db.scalars(
        select(IncidenciaCobro)
        .where(IncidenciaCobro.restaurante_id == restaurante_id, IncidenciaCobro.estado == "abierta")
        .order_by(IncidenciaCobro.creado_en)
    )
    ajustes = await db.scalars(
        select(SesionMesa).where(SesionMesa.restaurante_id == restaurante_id, SesionMesa.requiere_ajuste.is_(True)).order_by(SesionMesa.cerrada_en)
    )
    saldos = await db.execute(
        select(MovimientoSaldo.sesion_id, MovimientoSaldo.comensal_id, Comensal.alias, Mesa.numero, SesionMesa.estado,
               func.sum(MovimientoSaldo.monto_centavos))
        .join(Comensal, Comensal.id == MovimientoSaldo.comensal_id)
        .join(SesionMesa, SesionMesa.id == MovimientoSaldo.sesion_id)
        .join(Mesa, Mesa.id == SesionMesa.mesa_id)
        .where(MovimientoSaldo.restaurante_id == restaurante_id)
        .group_by(MovimientoSaldo.sesion_id, MovimientoSaldo.comensal_id, Comensal.alias, Mesa.numero, SesionMesa.estado)
        .having(func.sum(MovimientoSaldo.monto_centavos) > 0)
    )
    return {
        "saldos_a_favor": [
            {"sesion_id": str(sid), "comensal_id": str(cid), "alias": alias, "mesa": numero, "sesion_estado": estado, "monto_centavos": int(total)}
            for sid, cid, alias, numero, estado, total in saldos
        ],
        "pagos_en_revision": [{**pagos.resumen(p), "sesion_id": str(p.sesion_id), "transaccion_id": p.pey_transaccion_id} for p in revision],
        "incidencias": [
            {
                "id": str(i.id), "transaccion_id": i.transaccion_id, "monto_centavos": i.monto_centavos, "moneda": i.moneda,
                "sesion_id": str(i.sesion_id) if i.sesion_id else None, "creado_en": i.creado_en.isoformat(),
            }
            for i in incidencias
        ],
        "sesiones_por_ajustar": [
            {"id": str(s.id), "folio": s.folio, "cerrada_en": s.cerrada_en.isoformat() if s.cerrada_en else None} for s in ajustes
        ],
    }


async def _evidencia(pey_de: FabricaPey, restaurante: Restaurante, transaccion_id: str | None) -> dict[str, Any] | None:
    """Consulta a pey para guardarla como evidencia. Si pey no responde, no se resuelve nada."""
    if not transaccion_id:
        return None
    cliente = pey_de(restaurante)
    try:
        return await cliente.transaccion(transaccion_id)
    except ERRORES_PEY as e:
        raise ErrorPago("No pudimos consultar la transacción en pey; intenta en un momento", 503) from e
    finally:
        await _cerrar(cliente)


async def resolver_incidencia(
    fabrica: async_sessionmaker[AsyncSession], pey_de: FabricaPey, staff_id: uuid.UUID, restaurante_id: uuid.UUID,
    incidencia_id: uuid.UUID, estado: str, motivo: str, referencia: str,
) -> IncidenciaCobro:
    async with fabrica() as db:
        inc = await db.get(IncidenciaCobro, incidencia_id)
        if inc is None or inc.restaurante_id != restaurante_id:
            raise ErrorPago("Esa incidencia no existe", 404)
        restaurante = await db.get(Restaurante, restaurante_id)
    evidencia = await _evidencia(pey_de, restaurante, inc.transaccion_id)
    async with fabrica() as db:
        inc = await db.scalar(select(IncidenciaCobro).where(IncidenciaCobro.id == incidencia_id).with_for_update())
        if inc.estado != "abierta":
            raise ErrorPago("Esa incidencia ya se resolvió")
        inc.estado = estado
        inc.resuelto_por = staff_id
        inc.resuelto_en = _ahora()
        inc.resolucion = {"motivo": motivo, "referencia": referencia, "pey": evidencia}
        await db.commit()
        return inc


async def resolver_revision(
    fabrica: async_sessionmaker[AsyncSession], pey_de: FabricaPey, staff_id: uuid.UUID, restaurante_id: uuid.UUID,
    pago_id: uuid.UUID, accion: str, motivo: str,
) -> Pago:
    """Pago en revisión. Se confirma solo si pey lo verifica PAID por el monto del pago.
    Si se cancela y sí entró dinero, ese dinero queda como saldo a favor del pagador: nunca se pierde."""
    async with fabrica() as db:
        pago = await db.get(Pago, pago_id)
        if pago is None or pago.restaurante_id != restaurante_id:
            raise ErrorPago("Ese pago no existe", 404)
        if pago.estado != "en_revision":
            raise ErrorPago(f"El pago está {pago.estado}, no en revisión")
        restaurante = await db.get(Restaurante, restaurante_id)
    tx = await _evidencia(pey_de, restaurante, pago.pey_transaccion_id)
    pagada = tx is not None and str(tx.get("status", "")).upper() == "PAID"
    recibido = a_centavos(tx.get("amount", 0)) if pagada else 0
    actor = sesiones.Actor("staff", staff_id)

    async with fabrica() as db:
        sesion, pago = await pagos._bloquear_pago(db, pago_id)
        if pago.estado != "en_revision":
            raise ErrorPago(f"El pago está {pago.estado}, no en revisión")
        evidencia = {"motivo": motivo, "por": str(staff_id), "en": _ahora().isoformat(), "pey": tx}
        if accion == "confirmar":
            if not pagada or recibido != pago.total_centavos or (tx.get("currency") or "MXN") != "MXN":
                raise ErrorPago("pey no confirma un pago por este monto; cancélalo para pasar el dinero a saldo a favor")
            pago.estado = "pendiente"  # regresa al flujo normal para que confirmar() aplique las reglas
            await db.flush()
            pago = await pagos.confirmar(db, pago.id, actor, pey_transaccion_id=pago.pey_transaccion_id)
        else:
            pago.estado = "cancelado"
            pago.motivo = motivo
            await db.flush()
            if recibido:
                if pago.pagador_id is None:
                    raise ErrorPago("Entró dinero de un pago sin pagador; regístralo como incidencia")
                db.add(MovimientoSaldo(
                    restaurante_id=restaurante_id, sesion_id=sesion.id, comensal_id=pago.pagador_id, tipo="excedente_pago",
                    monto_centavos=recibido, pago_id=pago.id, staff_id=staff_id, motivo=motivo,
                ))
                if sesion.estado == "cerrada":
                    sesion.requiere_ajuste = True
        pago.resolucion = evidencia
        sesiones.auditar(db, sesion, actor, f"pago.revision.{accion}", despues={"pago_id": str(pago.id), "recibido": recibido, "motivo": motivo})
        await db.flush()
        await _avisar(db, sesion.id)
        await db.commit()
        return pago


async def ajuste_revisado(db: AsyncSession, staff_id: uuid.UUID, restaurante_id: uuid.UUID, sesion_id: uuid.UUID, motivo: str) -> SesionMesa:
    sesion = await sesiones.bloquear_sesion(db, sesion_id, restaurante_id)
    if not sesion.requiere_ajuste:
        raise ErrorPago("Esa mesa no tiene ajustes pendientes")
    sesion.requiere_ajuste = False
    sesiones.auditar(db, sesion, sesiones.Actor("staff", staff_id), "sesion.ajuste_revisado", despues={"motivo": motivo})
    await db.commit()
    return sesion

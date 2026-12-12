"""Cobros CoDi: la parte que habla con pey, siempre fuera del candado de la base de datos.

Flujo (diseño v2, 3.1):
1. Transacción corta: se reserva el pago en `creando_cobro` y se hace commit.
2. Sin candado: POST /codi/qr a pey.
3. Transacción corta: QR guardado → `pendiente`; error de pey o timeout → `fallido`.

Un timeout libera la reserva porque el qrString nunca llegó a nadie: ese cobro no se
puede pagar. Si aun así llegara dinero, confirmar() lo trata como pago tardío.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cifrado import Cifrador
from app.config import Config
from app.modelos import Mesa, Pago, Restaurante, SesionMesa
from app.servicios import pagos, reparto, sesiones
from app.servicios.pagos import ErrorPago, Solicitud
from app.servicios.pey import ClientePey, PeyError, PeyHttp, PeySimulado, a_centavos, a_pesos

log = logging.getLogger("cuentas.cobros")

FabricaPey = Callable[[Restaurante], ClientePey]
SIN_RESPUESTA = "sin respuesta de pey"


def fabrica_pey(config: Config) -> FabricaPey:
    """Cliente de pey por restaurante: cada negocio cobra con su propia API key (cifrada)."""
    if config.pey_modo == "simulado":
        simulado = PeySimulado()
        return lambda _r: simulado
    cifrador = Cifrador(config.fernet_key)

    def crear(r: Restaurante) -> ClientePey:
        if not r.pey_api_key_cifrada:
            raise ErrorPago("Este restaurante todavía no conecta su cuenta de pey")
        return PeyHttp(cifrador.descifrar(r.pey_api_key_cifrada), config.pey_base_url)

    return crear


def num_ref(folio: int) -> str:
    """pey pide numRef de 1 a 7 dígitos; el folio da vueltas sin llegar a 0."""
    return str((folio - 1) % 9_999_999 + 1)


async def _cerrar(cliente: Any) -> None:
    cerrar = getattr(cliente, "cerrar", None)
    if cerrar:
        await cerrar()


async def _avisar(db: AsyncSession, sesion_id: uuid.UUID) -> None:
    sesion = await db.get(SesionMesa, sesion_id)
    await db.refresh(sesion)
    await sesiones.cambio(db, sesion, "sesion.pago")


async def crear_codi(
    fabrica: async_sessionmaker[AsyncSession],
    pey_de: FabricaPey,
    sesion_id: uuid.UUID,
    solicitud: Solicitud,
    actor: sesiones.Actor,
    idempotency_key: str,
) -> Pago:
    # 1. Reserva bajo candado y commit: otro intento ya ve estas porciones apartadas.
    async with fabrica() as db:
        pago, nuevo = await pagos.reservar(db, sesion_id, solicitud, actor, idempotency_key=idempotency_key)
        if not nuevo:
            return pago  # el mismo intento repetido: no se pide otro QR
        restaurante = await db.get(Restaurante, pago.restaurante_id)
        mesa = await db.scalar(select(Mesa).join(SesionMesa, SesionMesa.mesa_id == Mesa.id).where(SesionMesa.id == sesion_id))
        await _avisar(db, sesion_id)
        await db.commit()
        vigencia = restaurante.vigencia_qr_s
        concepto = f"{restaurante.nombre[:28]} mesa {mesa.numero}"[:40]
        try:
            cliente = pey_de(restaurante)
        except ErrorPago:
            await pagos.liberar(db, pago.id, "fallido", "el restaurante no tiene pey configurado", sesiones.Actor("sistema"))
            await _avisar(db, sesion_id)
            await db.commit()
            raise

    # 2. Sin candado ni transacción abierta: la llamada a pey puede tardar.
    motivo = None
    respuesta: dict[str, Any] = {}
    try:
        respuesta = await cliente.crear_qr(
            a_pesos(pago.total_centavos),
            concepto,
            num_ref(pago.folio),
            vigencia,
            {"pago_id": str(pago.id), "sesion_id": str(sesion_id), "restaurante_id": str(pago.restaurante_id)},
        )
        if not respuesta.get("id") or not respuesta.get("qrString"):
            motivo = "pey respondió sin QR"
    except PeyError as e:
        motivo = f"pey rechazó el cobro ({e.status} {e.tipo})" if 400 <= e.status < 500 else SIN_RESPUESTA
    except (httpx.TimeoutException, httpx.TransportError):
        motivo = SIN_RESPUESTA
    finally:
        await _cerrar(cliente)

    # 3. Resultado en otra transacción corta.
    async with fabrica() as db:
        if motivo:
            log.warning("cobro %s fallido: %s", pago.id, motivo)
            pago = await pagos.liberar(db, pago.id, "fallido", motivo, sesiones.Actor("sistema"))
        else:
            pago = await pagos.cobro_creado(
                db, pago.id, pey_cobro_id=respuesta["id"], qr_string=respuesta["qrString"],
                qr_image=respuesta.get("qrImage"), vigencia_s=vigencia,
            )
        await _avisar(db, sesion_id)
        await db.commit()
    if motivo:
        raise ErrorPago(f"No se pudo generar el QR ({motivo}). Intenta otra vez o paga con el mesero.", 502)
    return pago


async def cancelar_codi(
    fabrica: async_sessionmaker[AsyncSession],
    pey_de: FabricaPey,
    pago_id: uuid.UUID,
    actor: sesiones.Actor,
    motivo: str,
) -> Pago:
    """Cancela un QR pendiente, pero solo después de preguntarle a pey si ya se pagó."""
    async with fabrica() as db:
        pago = await db.get(Pago, pago_id)
        if pago is None:
            raise ErrorPago("Ese pago no existe", 404)
        if pago.estado in ("pagado", "cancelado", "expirado", "fallido"):
            return pago
        if pago.estado != "pendiente":
            raise ErrorPago(f"Un pago {pago.estado} no se puede cancelar")
        cliente = pey_de(await db.get(Restaurante, pago.restaurante_id))

    try:
        transacciones = await cliente.transacciones_qr(pago.pey_cobro_id)
    except (PeyError, httpx.TimeoutException, httpx.TransportError) as e:
        log.warning("no se pudo consultar el cobro %s antes de cancelar: %s", pago.id, e)
        raise ErrorPago("No pudimos confirmar con pey si ya se pagó; intenta en un momento", 503) from e
    finally:
        await _cerrar(cliente)
    pagada = next((t for t in transacciones if str(t.get("status", "")).upper() == "PAID"), None)

    async with fabrica() as db:
        if pagada is None:
            pago = await pagos.liberar(db, pago.id, "cancelado", motivo, actor)
        elif a_centavos(pagada.get("amount", 0)) == pago.total_centavos and pagada.get("currency", "MXN") == "MXN":
            # Ya se pagó: se confirma en vez de cancelar, porque el dinero entró.
            pago = await pagos.confirmar(db, pago.id, sesiones.Actor("sistema"), pey_transaccion_id=pagada.get("id"))
        else:
            pago = await pagos.liberar(db, pago.id, "en_revision", f"pey reporta otro monto ({pagada.get('amount')})", actor)
        await _avisar(db, pago.sesion_id)
        await db.commit()
    return pago


async def cotizar(db: AsyncSession, sesion_id: uuid.UUID, solicitud: Solicitud) -> dict[str, int]:
    """Lo que costaría el pago ahora mismo. No reserva nada: al confirmar se recalcula."""
    porciones = await pagos.porciones_pagables(db, sesion_id)
    try:
        plan = reparto.planear_pago(
            porciones,
            solicitud.beneficiario_id or solicitud.pagador_id,
            solicitud.opcion,
            monto=solicitud.monto,
            personas=solicitud.personas,
            propina_porcentaje=solicitud.propina_porcentaje,
            propina_monto=solicitud.propina_monto,
        )
    except reparto.ErrorReparto as e:
        raise ErrorPago(str(e)) from e
    return {"monto_consumo_centavos": plan.consumo, "propina_centavos": plan.propina, "total_centavos": plan.total}

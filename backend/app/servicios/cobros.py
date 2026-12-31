"""Cobros CoDi: la parte que habla con pey, siempre fuera del candado de la base de datos.

Flujo (diseño v2, 3.1):
1. Transacción corta: se reserva el pago en `creando_cobro` y se hace commit.
2. Sin candado: se pide a pey un QR o, si se paga en el mismo celular, una notificación al banco.
3. Transacción corta: cobro guardado → `pendiente`; error de pey o timeout → `fallido`.

Un timeout libera la reserva porque el qrString nunca llegó a nadie: ese cobro no se
puede pagar. Si aun así llegara dinero, confirmar() lo trata como pago tardío.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from typing import Any

import httpx
from cryptography.fernet import InvalidToken
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.cifrado import Cifrador
from app.config import Config
from app.modelos import Mesa, Pago, Restaurante, SesionMesa
from app.servicios import division, pagos, reparto, sesiones
from app.servicios.pagos import ErrorPago, Solicitud
from app.servicios.pey import ClientePey, PeyError, PeyHttp, PeySimulado, a_pesos, es_llave
from app.servicios.transacciones import ERRORES_PEY, aplicar_pagadas, avisar, pagadas_del_cobro

log = logging.getLogger("cuentas.cobros")

FabricaPey = Callable[[Restaurante], ClientePey]
SIN_RESPUESTA = "sin respuesta de pey"


class LlaveInvalida(ErrorPago):
    """No hay forma de usar la llave de pey guardada; el dueño tiene que volver a ponerla."""


def fabrica_pey(config: Config) -> FabricaPey:
    """Cliente de pey por restaurante: cada negocio cobra con su propia API key (cifrada)."""
    if config.pey_modo == "simulado":
        simulado = PeySimulado()
        return lambda _r: simulado
    cifrador = Cifrador(config.fernet_key)

    def crear(r: Restaurante) -> ClientePey:
        if not r.pey_api_key_cifrada:
            raise ErrorPago("Este restaurante todavía no conecta su cuenta de pey")
        try:
            llave = cifrador.descifrar(r.pey_api_key_cifrada)
        except InvalidToken as e:  # se guardó con otra FERNET_KEY
            raise LlaveInvalida("El restaurante tiene que volver a guardar su llave de pey") from e
        return PeyHttp(llave, config.pey_base_url)

    return crear


def num_ref(folio: int) -> str:
    """pey pide numRef de 1 a 7 dígitos; el folio da vueltas sin llegar a 0."""
    return str((folio - 1) % 9_999_999 + 1)


async def _cerrar(cliente: Any) -> None:
    cerrar = getattr(cliente, "cerrar", None)
    if cerrar:
        await cerrar()


async def marcar_llave(db: AsyncSession, restaurante_id: uuid.UUID, *, rechazada: bool) -> None:
    """Anota si pey acepta la llave del restaurante, para avisarle al dueño. Solo escribe si cambió."""
    columna = Restaurante.pey_llave_rechazada_en
    await db.execute(
        update(Restaurante)
        .where(Restaurante.id == restaurante_id, columna.is_(None) if rechazada else columna.is_not(None))
        .values(pey_llave_rechazada_en=func.now() if rechazada else None)
        .execution_options(synchronize_session=False)
    )


async def crear_codi(
    fabrica: async_sessionmaker[AsyncSession],
    pey_de: FabricaPey,
    sesion_id: uuid.UUID,
    solicitud: Solicitud,
    actor: sesiones.Actor,
    idempotency_key: str,
    telefono: str | None = None,
) -> Pago:
    """`telefono` solo pasa hacia pey para mandar la notificación: no se guarda ni se registra."""
    # 1. Reserva bajo candado y commit: otro intento ya ve estas porciones apartadas.
    async with fabrica() as db:
        pago, nuevo = await pagos.reservar(db, sesion_id, solicitud, actor, idempotency_key=idempotency_key)
        if not nuevo:
            return pago  # el mismo intento repetido: no se pide otro cobro
        restaurante = await db.get(Restaurante, pago.restaurante_id)
        mesa = await db.scalar(select(Mesa).join(SesionMesa, SesionMesa.mesa_id == Mesa.id).where(SesionMesa.id == sesion_id))
        if telefono and not restaurante.cobro_a_banco:
            raise ErrorPago("Este restaurante todavía no manda cobros al banco; paga con el QR")
        await avisar(db, sesion_id)
        await db.commit()
        vigencia = restaurante.vigencia_qr_s
        concepto = f"{restaurante.nombre[:28]} mesa {mesa.numero}"[:40]
        try:
            cliente = pey_de(restaurante)
        except ErrorPago as e:
            if isinstance(e, LlaveInvalida):
                await marcar_llave(db, pago.restaurante_id, rechazada=True)
            await pagos.liberar(db, pago.id, "fallido", "el restaurante no tiene pey configurado", sesiones.Actor("sistema"))
            await avisar(db, sesion_id)
            await db.commit()
            raise

    # 2. Sin candado ni transacción abierta: la llamada a pey puede tardar.
    motivo = None
    llave_mala = False
    respuesta: dict[str, Any] = {}
    cobro_id = None
    try:
        comunes = (
            concepto, num_ref(pago.folio), vigencia,
            {"pago_id": str(pago.id), "sesion_id": str(sesion_id), "restaurante_id": str(pago.restaurante_id)},
        )
        if telefono:
            respuesta = await cliente.crear_push(a_pesos(pago.total_centavos), telefono, *comunes)
            cobro_id = respuesta.get("transactionId")
        else:
            respuesta = await cliente.crear_qr(a_pesos(pago.total_centavos), *comunes)
            cobro_id = respuesta.get("id") if respuesta.get("qrString") else None
        if not cobro_id:
            motivo = "pey respondió sin el cobro"
    except PeyError as e:
        llave_mala = es_llave(e)
        motivo = f"pey rechazó el cobro ({e.status} {e.tipo})" if 400 <= e.status < 500 else SIN_RESPUESTA
    except (httpx.TimeoutException, httpx.TransportError):
        motivo = SIN_RESPUESTA
    finally:
        await _cerrar(cliente)

    # 3. Resultado en otra transacción corta.
    async with fabrica() as db:
        if llave_mala or not motivo:
            await marcar_llave(db, pago.restaurante_id, rechazada=llave_mala)
        if motivo:
            log.warning("cobro %s fallido: %s", pago.id, motivo)
            pago = await pagos.liberar(db, pago.id, "fallido", motivo, sesiones.Actor("sistema"))
        else:
            pago = await pagos.cobro_creado(
                db, pago.id, pey_cobro_id=str(cobro_id), qr_string=respuesta.get("qrString"),
                qr_image=respuesta.get("qrImage"), vigencia_s=vigencia,
            )
        await avisar(db, sesion_id)
        await db.commit()
    if motivo:
        que = "mandar el cobro a tu banco" if telefono else "generar el QR"
        raise ErrorPago(f"No se pudo {que} ({motivo}). Intenta otra vez o paga con el mesero.", 502)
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
        if pago.estado in ("pagado", "en_revision", "cancelado", "expirado", "fallido"):
            return pago
        if pago.estado != "pendiente":
            raise ErrorPago(f"Un pago {pago.estado} no se puede cancelar")
        cliente = pey_de(await db.get(Restaurante, pago.restaurante_id))

    try:
        pagadas = await pagadas_del_cobro(cliente, pago.canal, pago.pey_cobro_id)
    except ERRORES_PEY as e:
        log.warning("no se pudo consultar el cobro %s antes de cancelar: %s", pago.id, e)
        raise ErrorPago("No pudimos confirmar con pey si ya se pagó; intenta en un momento", 503) from e
    finally:
        await _cerrar(cliente)
    if pagadas:  # entró dinero: se registra igual que si lo hubiera avisado el webhook
        await aplicar_pagadas(fabrica, pago.restaurante_id, pago.pey_cobro_id, pagadas)

    async with fabrica() as db:
        _, pago = await pagos.bloquear_pago(db, pago_id)
        if pago.estado != "pendiente":  # se pagó, quedó en revisión o alguien más lo resolvió
            return pago
        if pagadas:
            raise ErrorPago("pey reporta un pago que no pudimos registrar, así que no se cancela; avísale al restaurante", 503)
        pago = await pagos.liberar(db, pago.id, "cancelado", motivo, actor)
        await avisar(db, pago.sesion_id)
        await db.commit()
    return pago


async def cotizar(db: AsyncSession, sesion_id: uuid.UUID, solicitud: Solicitud) -> dict[str, int]:
    """Lo que costaría el pago ahora mismo. No reserva nada: al confirmar se recalcula."""
    personas = solicitud.personas
    if solicitud.opcion == "dividir":
        personas, _ = await division.partes_libres(db, await db.get(SesionMesa, sesion_id), personas)
    porciones = await pagos.porciones_pagables(db, sesion_id)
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
    return {"monto_consumo_centavos": plan.consumo, "propina_centavos": plan.propina, "total_centavos": plan.total}

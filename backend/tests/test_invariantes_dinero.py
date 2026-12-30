"""El dinero cuadra después de cualquier secuencia de operaciones, no solo en los casos escritos a mano."""

import random
import uuid

import pytest
from sqlalchemy import func, select

from app import db
from app.modelos import AplicacionPago, MovimientoSaldo, Pago
from app.servicios import pagos
from app.servicios.pagos import ErrorPago, Solicitud
from tests.test_motor_pagos import SISTEMA, con_qr, mesa, paso, reservar, sin_errores  # noqa: F401

PASOS = 40


async def cuadre(sesion_id):
    """(recibido por consumo, aplicado a platillos, saldo a favor) de los pagos con dinero nuevo."""
    async with db.fabrica()() as s:
        pagado = (Pago.sesion_id == sesion_id, Pago.estado == "pagado")
        recibido = await s.scalar(select(func.coalesce(func.sum(Pago.monto_consumo_centavos), 0)).where(*pagado, Pago.metodo != "saldo"))
        aplicado = await s.scalar(select(func.coalesce(func.sum(AplicacionPago.monto_centavos), 0)).join(Pago).where(*pagado))
        saldo = await s.scalar(select(func.coalesce(func.sum(MovimientoSaldo.monto_centavos), 0)).where(MovimientoSaldo.sesion_id == sesion_id))
        return int(recibido), int(aplicado), int(saldo)


@pytest.mark.parametrize("semilla", range(6))
async def test_el_dinero_cuadra_en_cualquier_orden(mesa, semilla):  # noqa: F811
    azar = random.Random(semilla)
    cobros: list[uuid.UUID] = []
    hechas = 0
    for _ in range(PASOS):
        quien, otro = azar.sample(["ana", "luis"], 2)
        accion = azar.choice(["codi", "confirmar", "confirmar", "liberar", "efectivo", "saldo"])
        opcion = azar.choice(["mis_platillos", "toda_la_cuenta", "otra_cantidad"])
        extra = {"monto": azar.randint(1, 20000)} if opcion == "otra_cantidad" else {}
        beneficiario = mesa[otro] if opcion == "mis_platillos" and azar.random() < 0.3 else None
        solicitud = Solicitud(accion, opcion, mesa[quien], beneficiario, **extra)
        try:
            if accion == "codi":
                pago, _ = await reservar(mesa, solicitud, idempotency_key=str(uuid.uuid4()))
                cobros.append((await con_qr(pago)).id)
            elif accion in ("efectivo", "saldo"):
                await reservar(mesa, solicitud, operacion_id=str(uuid.uuid4()))
            elif not cobros:
                continue
            elif accion == "confirmar":
                await paso(pagos.confirmar, azar.choice(cobros), SISTEMA)
            else:
                await paso(pagos.liberar, azar.choice(cobros), azar.choice(["expirado", "cancelado"]), "azar", SISTEMA)
            hechas += 1
        except ErrorPago:
            pass  # rechazar es válido; dejar el dinero descuadrado no
        await sin_errores(mesa)
        recibido, aplicado, saldo = await cuadre(mesa["sesion"])
        assert recibido == aplicado + saldo
    assert hechas > 3  # la secuencia de verdad movió dinero

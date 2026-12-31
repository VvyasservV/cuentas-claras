"""El dinero cuadra después de cualquier secuencia de operaciones, no solo en los casos escritos a mano."""

import random
import uuid

import pytest
from sqlalchemy import func, select

from app import db
from app.modelos import AplicacionPago, Comensal, Item, MovimientoSaldo, Pago
from app.servicios import pagos, pedidos, sesiones
from app.servicios.pagos import Solicitud
from app.servicios.sesiones import ErrorSesion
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


async def repartir_al_azar(m, azar):
    """Cambia quién comparte un platillo ya enviado, como lo haría el mesero."""
    async with db.fabrica()() as s:
        sesion = await sesiones.bloquear_sesion(s, m["sesion"])
        items = list(await s.scalars(select(Item).where(Item.sesion_id == sesion.id, Item.ronda_id.is_not(None)).order_by(Item.creado_en, Item.id)))
        quienes = azar.sample([m["ana"], m["luis"]], azar.randint(1, 2))
        await pedidos.aplicar_reparto(s, sesion, await s.get(Comensal, m["ana"]), azar.choice(items), [(c, azar.randint(1, 3)) for c in quienes])


@pytest.mark.parametrize("semilla", range(10))
async def test_el_dinero_cuadra_en_cualquier_orden(mesa, semilla):  # noqa: F811
    azar = random.Random(semilla)
    cobros: list[uuid.UUID] = []
    hechas = 0
    for _ in range(PASOS):
        quien, otro = azar.sample(["ana", "luis"], 2)
        accion = azar.choice(["codi", "confirmar", "confirmar", "liberar", "efectivo", "saldo", "repartir"])
        opcion = azar.choice(["mis_platillos", "toda_la_cuenta", "otra_cantidad", "dividir"])
        extra = {"monto": azar.randint(1, 20000)} if opcion == "otra_cantidad" else {}
        extra |= {"personas": azar.randint(1, 5)} if opcion == "dividir" else {}
        beneficiario = mesa[otro] if opcion == "mis_platillos" and azar.random() < 0.3 else None
        solicitud = Solicitud(accion, opcion, mesa[quien], beneficiario, **extra)
        try:
            if accion == "repartir":
                await repartir_al_azar(mesa, azar)
            elif accion == "codi":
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
        except ErrorSesion:
            pass  # rechazar es válido; dejar el dinero descuadrado no
        await sin_errores(mesa)
        recibido, aplicado, saldo = await cuadre(mesa["sesion"])
        assert recibido == aplicado + saldo
    assert hechas > 3  # la secuencia de verdad movió dinero

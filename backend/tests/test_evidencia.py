"""De cada pago se guarda lo que sirve para conciliarlo, nunca la cuenta de quien pagó."""

import importlib.util
import json
from pathlib import Path

import pytest
from sqlalchemy import text

from app import db
from app.servicios.evidencia import resumen
from tests.conftest import CLABE_SIMULADA, cuentas_guardadas
from tests.test_cobro_codi import mesa, simulado  # noqa: F401
from tests.test_conciliacion import conectado, mandar, qr_pagado  # noqa: F401

TX = {
    "id": "TX1", "status": "PAID", "amount": 240.0, "currency": "MXN", "paymentMethod": "CODI", "payableId": CLABE_SIMULADA,
    "dateCreated": 1, "datePaid": 2, "senderName": "Persona Inventada",
    "metadata": {"clabe": CLABE_SIMULADA, "bankCode": "40002", "trackingKey": "RASTREO1", "externalMetadata": {"pago_id": "P1", "otro": "x"}},
}
CORTO = {"id": "TX1", "status": "PAID", "amount": 240.0, "currency": "MXN", "dateCreated": 1, "datePaid": 2, "trackingKey": "RASTREO1", "pago_id": "P1"}


def migracion():
    ruta = Path(__file__).parents[1] / "migraciones/versions/0016_sin_datos_bancarios.py"
    spec = importlib.util.spec_from_file_location("m0016", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


async def leer(consulta):
    async with db.fabrica()() as s:
        return (await s.execute(text(consulta))).scalars().all()


def test_solo_pasan_los_campos_de_la_lista():
    assert resumen(TX) == CORTO
    assert resumen(resumen(TX)) == CORTO  # recortar dos veces no pierde nada


@pytest.mark.parametrize("raro", [None, [], "texto", {"metadata": "texto"}, {"id": {"clabe": CLABE_SIMULADA}}, {"metadata": {"externalMetadata": [1]}}])
def test_una_respuesta_rara_no_truena_ni_se_cuela(raro):
    assert resumen(raro) in ({}, None)


async def test_el_aviso_de_pago_se_guarda_recortado(conectado):  # noqa: F811
    pago, evento = await qr_pagado(conectado)
    assert CLABE_SIMULADA in json.dumps(evento)  # pey sí la manda
    assert (await mandar(conectado, evento)).json()["resultado"] == "pagado"
    [guardado] = await leer("SELECT payload FROM webhook_recibido")
    assert guardado["transactionId"] == evento["transactionId"] and guardado["pago_id"] == pago["id"]
    assert await leer("SELECT clave_rastreo FROM pago") == [evento["metadata"]["trackingKey"]] == [guardado["trackingKey"]]


async def test_un_pago_sin_duenio_conserva_con_que_aclararlo(conectado):  # noqa: F811
    _, evento = await qr_pagado(conectado)
    tx = simulado(conectado).transacciones[evento["transactionId"]]
    tx["payableId"], tx["metadata"]["externalMetadata"], evento["codiQrId"] = "OTRO", {}, "OTRO"
    assert (await mandar(conectado, evento)).json()["resultado"] == "incidencia"
    [i] = (await conectado["dueno"].get("/api/panel/bandeja")).json()["incidencias"]
    r = await conectado["dueno"].post(f"/api/panel/incidencias/{i['id']}/resolver", json={"estado": "resuelta", "motivo": "se devolvió", "referencia": "DEV-1"})
    assert r.status_code == 200
    [payload], [resolucion] = await leer("SELECT payload FROM incidencia_cobro"), await leer("SELECT resolucion FROM incidencia_cobro")
    assert payload == resolucion["pey"] and payload["trackingKey"] == tx["metadata"]["trackingKey"] and payload["amount"] == tx["amount"]
    assert resolucion["referencia"] == "DEV-1"


async def test_la_migracion_recorta_lo_que_ya_estaba(conectado):  # noqa: F811
    _, evento = await qr_pagado(conectado)
    tx = simulado(conectado).transacciones[evento["transactionId"]]
    tx["amount"] = 100.0
    assert (await mandar(conectado, evento)).json()["resultado"] == "en_revision"
    segundo = {**tx, "id": "TX-SUELTA"}
    async with db.fabrica()() as s:  # como lo dejaba la versión anterior
        viejo = {"tx": json.dumps(tx), "ev": json.dumps(evento), "dos": json.dumps(segundo)}
        await s.execute(text("UPDATE webhook_recibido SET payload = CAST(:ev AS jsonb)"), {"ev": viejo["ev"]})
        await s.execute(text("UPDATE pago SET resolucion = jsonb_build_object('transaccion', CAST(:tx AS jsonb))"), {"tx": viejo["tx"]})
        for n, pey in (("A", "CAST(:dos AS jsonb)"), ("B", "'null'")):
            await s.execute(text(
                "INSERT INTO incidencia_cobro (id, restaurante_id, transaccion_id, payload, estado, resuelto_por, resolucion) "
                "SELECT gen_random_uuid(), r.id, :n, CAST(:dos AS jsonb), 'resuelta', u.id, "
                f"jsonb_build_object('motivo', 'm', 'pey', CAST({pey} AS jsonb)) FROM restaurante r JOIN usuario_staff u ON u.restaurante_id = r.id AND u.rol = 'dueno'"
            ), {"n": n, "dos": viejo["dos"]})
        await s.commit()
    assert set(await cuentas_guardadas()) == {"incidencia_cobro.payload", "incidencia_cobro.resolucion", "pago.resolucion", "webhook_recibido.payload"}

    for _ in range(2):  # correrla de nuevo no cambia nada
        async with db.fabrica()() as s:
            for orden in migracion().LIMPIEZA:
                await s.execute(text(orden))
            await s.commit()
        assert await cuentas_guardadas() == []
        assert await leer("SELECT payload FROM webhook_recibido") == [resumen(evento)]
        assert await leer("SELECT resolucion FROM pago") == [{"transaccion": resumen(tx)}]
        assert await leer("SELECT payload FROM incidencia_cobro") == [resumen(segundo)] * 2
        assert await leer("SELECT resolucion FROM incidencia_cobro ORDER BY transaccion_id") == [{"motivo": "m", "pey": resumen(segundo)}, {"motivo": "m", "pey": None}]

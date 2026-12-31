"""Webhook de pey, barrido y bandeja del dueño (diseño v2, 3.2 y 3.4)."""

import base64
import json
import os
import uuid
from datetime import datetime, timezone

import httpx
import pytest_asyncio
from sqlalchemy import text
from standardwebhooks.webhooks import Webhook

from app import db
from app.servicios import conciliacion
from tests.conftest import cliente
from tests.test_cobro_codi import PeyQueFalla, cuenta, mesa, pagar, simulado, usar_pey  # noqa: F401
from tests.test_cobro_mesero import mesero  # noqa: F401

SECRETO = "whsec_" + base64.b64encode(os.urandom(24)).decode()


@pytest_asyncio.fixture
async def conectado(mesa, dueno):  # noqa: F811
    r = await dueno.put("/api/panel/pey", json={"webhook_secret": SECRETO})
    assert r.status_code == 200 and r.json()["webhook"] is True
    mesa["webhook_url"] = r.json()["webhook_url"]
    mesa["dueno"] = dueno
    return mesa


async def mandar(m, evento, evento_id=None, secreto=SECRETO):
    cuerpo = json.dumps(evento)
    evento_id = evento_id or f"msg_{uuid.uuid4().hex}"
    ahora = datetime.now(timezone.utc)
    headers = {
        "webhook-id": evento_id,
        "webhook-timestamp": str(int(ahora.timestamp())),
        "webhook-signature": Webhook(secreto).sign(evento_id, ahora, cuerpo),
        "content-type": "application/json",
    }
    async with cliente(m["app"]) as pey:
        return await pey.post(m["webhook_url"], content=cuerpo, headers=headers)


def idc_de(m, pago_id):
    return next(k for k, c in simulado(m).cobros.items() if c["metadata"]["pago_id"] == pago_id)


async def qr_pagado(m, quien="ana"):
    pago = (await pagar(m, quien)).json()
    return pago, simulado(m).simular_pago(idc_de(m, pago["id"]))


async def barrer(m):
    return await conciliacion.barrer(db.fabrica(), m["app"].state.pey_de)


async def test_mismo_webhook_tres_veces_aplica_una(conectado):
    _, evento = await qr_pagado(conectado)
    resultados = [(await mandar(conectado, evento, "msg_1")).json()["resultado"] for _ in range(3)]
    assert resultados == ["pagado", "duplicado", "duplicado"]
    otro_evento = await mandar(conectado, evento, "msg_2")  # misma transacción, otro evento
    assert otro_evento.json()["resultado"] == "duplicado"
    assert (await cuenta(conectado))["pagado_centavos"] == 24000


async def test_firma_invalida_es_401(conectado):
    _, evento = await qr_pagado(conectado)
    otro = "whsec_" + base64.b64encode(os.urandom(24)).decode()
    assert (await mandar(conectado, evento, secreto=otro)).status_code == 401
    assert (await cuenta(conectado))["pagado_centavos"] == 0


async def test_pey_caido_da_503_y_el_reintento_aplica(conectado):
    _, evento = await qr_pagado(conectado)
    original = usar_pey(conectado, PeyQueFalla(httpx.ConnectError("caído")))
    assert (await mandar(conectado, evento, "msg_r")).status_code == 503
    conectado["app"].state.pey_de = original
    r = await mandar(conectado, evento, "msg_r")
    assert r.status_code == 200 and r.json()["resultado"] == "pagado"


async def test_transaccion_no_pagada_da_503(conectado):
    _, evento = await qr_pagado(conectado)
    simulado(conectado).transacciones[evento["transactionId"]]["status"] = "PENDING"
    assert (await mandar(conectado, evento)).status_code == 503


async def test_monto_distinto_queda_en_revision_sin_aplicar(conectado):
    pago, evento = await qr_pagado(conectado)
    simulado(conectado).transacciones[evento["transactionId"]]["amount"] = 100.0
    assert (await mandar(conectado, evento)).json()["resultado"] == "en_revision"
    c = await cuenta(conectado)
    assert c["pagado_centavos"] == 0 and c["reservado_centavos"] == 0
    bandeja = (await conectado["dueno"].get("/api/panel/bandeja")).json()
    assert [p["id"] for p in bandeja["pagos_en_revision"]] == [pago["id"]]

    url = f"/api/panel/pagos/{pago['id']}/resolver"
    assert (await conectado["dueno"].post(url, json={"accion": "confirmar", "motivo": "revisé"})).status_code == 409
    r = await conectado["dueno"].post(url, json={"accion": "cancelar", "motivo": "pagó otro monto"})
    assert r.json()["estado"] == "cancelado"
    assert (await cuenta(conectado))["saldo_a_favor"] == {conectado["ana_id"]: 10000}  # el dinero no se pierde


async def test_transaccion_desconocida_va_a_incidencias(conectado):
    _, evento = await qr_pagado(conectado)
    tx = simulado(conectado).transacciones[evento["transactionId"]]
    tx["payableId"] = "OTRO-QR"
    tx["metadata"]["externalMetadata"] = {}
    evento["codiQrId"] = "OTRO-QR"
    assert (await mandar(conectado, evento)).json()["resultado"] == "incidencia"
    assert (await cuenta(conectado))["pagado_centavos"] == 0
    bandeja = (await conectado["dueno"].get("/api/panel/bandeja")).json()
    inc = bandeja["incidencias"][0]
    assert inc["transaccion_id"] == evento["transactionId"]
    r = await conectado["dueno"].post(f"/api/panel/incidencias/{inc['id']}/resolver",
                                      json={"estado": "resuelta", "motivo": "se devolvió por SPEI", "referencia": "DEV-1"})
    assert r.json()["estado"] == "resuelta"
    assert (await conectado["dueno"].get("/api/panel/bandeja")).json()["incidencias"] == []


async def test_pagar_dos_veces_el_mismo_qr_deja_el_segundo_en_la_bandeja(conectado):
    pago, primero = await qr_pagado(conectado)
    assert (await mandar(conectado, primero)).json()["resultado"] == "pagado"
    segundo = simulado(conectado).simular_pago(idc_de(conectado, pago["id"]))
    assert segundo["transactionId"] != primero["transactionId"]
    assert (await mandar(conectado, segundo)).json()["resultado"] == "incidencia"
    assert (await cuenta(conectado))["pagado_centavos"] == 24000
    bandeja = (await conectado["dueno"].get("/api/panel/bandeja")).json()
    assert [i["transaccion_id"] for i in bandeja["incidencias"]] == [segundo["transactionId"]]


async def test_tardio_con_mesa_cerrada_va_a_la_bandeja(conectado, mesero):  # noqa: F811
    pago, evento = await qr_pagado(conectado)
    async with db.fabrica()() as s:
        await s.execute(text("UPDATE pago SET expira_en = now() - interval '1 minute' WHERE id = :id"), {"id": uuid.UUID(pago["id"])})
        await s.commit()
    simulado(conectado).transacciones.clear()  # el barrido no ve el pago todavía
    assert (await barrer(conectado))["expirados"] == 1
    r = await mesero.post(f"/api/mesero/sesiones/{conectado['sesion']}/cerrar", json={"motivo": "se fueron"})
    assert r.status_code == 200
    simulado(conectado).simular_pago(idc_de(conectado, pago["id"]))
    tx_id = next(iter(simulado(conectado).transacciones))
    evento = {**evento, "transactionId": tx_id}
    assert (await mandar(conectado, evento)).json()["resultado"] == "pagado"
    bandeja = (await conectado["dueno"].get("/api/panel/bandeja")).json()
    assert [s["id"] for s in bandeja["sesiones_por_ajustar"]] == [conectado["sesion"]]
    r = await conectado["dueno"].post(f"/api/panel/sesiones/{conectado['sesion']}/ajuste-revisado", json={"motivo": "se aplicó a su pizza"})
    assert r.json()["requiere_ajuste"] is False


async def test_barrido_resuelve_atorados_vencidos_y_pagados(conectado):
    a = (await pagar(conectado, "ana")).json()
    b = (await pagar(conectado, "beto")).json()
    simulado(conectado).simular_pago(idc_de(conectado, b["id"]))
    async with db.fabrica()() as s:
        await s.execute(text("UPDATE pago SET expira_en = now() - interval '1 minute' WHERE estado = 'pendiente'"))
        await s.commit()
    assert await barrer(conectado) == {"atorados": 0, "expirados": 1, "pagados": 1, "en_revision": 0, "sin_respuesta": 0}
    c = await cuenta(conectado)
    assert c["pagado_centavos"] == 8500 and c["reservado_centavos"] == 0
    assert a["id"] != b["id"]


async def test_barrido_marca_fallido_lo_que_se_quedo_creando(conectado):
    from app.servicios import pagos, sesiones

    # El servidor apartó el cobro y se cayó antes de terminar de hablar con pey.
    async with db.fabrica()() as s:
        await pagos.reservar(s, uuid.UUID(conectado["sesion"]), pagos.Solicitud("codi", "mis_platillos", uuid.UUID(conectado["ana_id"])),
                             sesiones.Actor("sistema"), idempotency_key="k-atorado")
        await s.execute(text("UPDATE pago SET creado_en = now() - interval '5 minutes'"))
        await s.commit()
    assert (await cuenta(conectado))["reservado_centavos"] == 0  # ya no aparta aunque siga creando
    assert (await barrer(conectado))["atorados"] == 1
    async with db.fabrica()() as s:
        assert (await s.execute(text("SELECT estado FROM pago"))).scalar_one() == "fallido"


async def test_barrido_sin_respuesta_de_pey_no_expira(conectado):
    await pagar(conectado, "ana")
    async with db.fabrica()() as s:
        await s.execute(text("UPDATE pago SET expira_en = now() - interval '1 minute'"))
        await s.commit()
    usar_pey(conectado, PeyQueFalla(httpx.ReadTimeout("lento")))
    assert (await barrer(conectado))["sin_respuesta"] == 1
    async with db.fabrica()() as s:
        assert (await s.execute(text("SELECT estado FROM pago"))).scalar_one() == "pendiente"


async def test_mesero_no_ve_la_bandeja(mesero):  # noqa: F811
    assert (await mesero.get("/api/panel/bandeja")).status_code == 403


async def test_webhook_sin_secreto_configurado_es_404(mesa):  # noqa: F811
    async with cliente(mesa["app"]) as pey:
        r = await pey.post(f"/api/webhooks/pey/{uuid.uuid4()}", content="{}")
    assert r.status_code == 404

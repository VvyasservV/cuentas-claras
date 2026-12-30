"""Cancelar lo ya pagado, devoluciones, conservar crédito y reabrir mesa (diseño v2, 3.6)."""

import uuid

from sqlalchemy import text

from app import db
from app.servicios import pagos
from tests.conftest import cliente
from tests.test_cobro_codi import mesa, pagar, simulado  # noqa: F401
from tests.test_cobro_mesero import mesero  # noqa: F401
from tests.test_pedidos import unir


async def snap(m):
    return (await m["ana"].get(f"/api/sesiones/{m['sesion']}")).json()


async def item_de(m, nombre):
    s = await snap(m)
    return next(i for r in s["rondas"] for i in r["items"] if i["nombre"] == nombre)


async def efectivo(mesero, m, quien, **extra):  # noqa: F811
    r = await mesero.post(f"/api/mesero/sesiones/{m['sesion']}/pagos", json={
        "metodo": "efectivo", "opcion": "mis_platillos", "pagador_id": m[f"{quien}_id"], "operacion_id": str(uuid.uuid4()), **extra,
    })
    assert r.status_code == 201, r.text
    return r.json()


async def sin_errores(m):
    async with db.fabrica()() as s:
        assert await pagos.revisar_invariantes(s, uuid.UUID(m["sesion"])) == []


async def test_cancelar_platillo_pagado_da_saldo_sin_devolver_propina(mesa, mesero):  # noqa: F811
    await efectivo(mesero, mesa, "ana", propina_porcentaje=10)
    pizza = await item_de(mesa, "pizza")
    r = await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "llegó fría"})
    assert r.status_code == 200, r.text
    cuenta = r.json()["cuenta"]
    assert cuenta["saldo_a_favor"] == {mesa["ana_id"]: 24000}  # los $24 de propina no regresan solos
    assert (cuenta["consumo_centavos"], cuenta["pagado_centavos"], cuenta["saldo_centavos"]) == (8500, 0, 8500)
    await sin_errores(mesa)


async def test_cobro_pendiente_de_un_platillo_cancelado_se_va_a_saldo(mesa, mesero):  # noqa: F811
    from app.servicios import conciliacion

    pago = (await pagar(mesa, "ana")).json()
    pizza = await item_de(mesa, "pizza")
    assert (await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "se acabó"})).status_code == 200
    idc = next(k for k, c in simulado(mesa).cobros.items() if c["metadata"]["pago_id"] == pago["id"])
    tx = simulado(mesa).simular_pago(idc)
    async with db.fabrica()() as s:
        await conciliacion.aplicar_transaccion(s, (await s.execute(text("select id from restaurante"))).scalar_one(),
                                               simulado(mesa).transacciones[tx["transactionId"]], idc)
        await s.commit()
    assert (await snap(mesa))["cuenta"]["saldo_a_favor"] == {mesa["ana_id"]: 24000}
    await sin_errores(mesa)


async def test_devolucion_solo_del_dueno_y_sin_duplicar(mesa, mesero, dueno):  # noqa: F811
    await efectivo(mesero, mesa, "ana")
    pizza = await item_de(mesa, "pizza")
    await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "error de captura"})
    url = f"/api/panel/sesiones/{mesa['sesion']}/devoluciones"
    datos = {"comensal_id": mesa["ana_id"], "monto_centavos": 10000, "referencia": "DEV-1", "motivo": "se le regresó en efectivo"}
    assert (await mesero.post(url, json=datos)).status_code == 403
    r = await dueno.post(url, json=datos)
    assert r.status_code == 201 and r.json()["saldo_a_favor"] == 14000
    otra = await dueno.post(url, json=datos)  # doble click
    assert otra.json()["saldo_a_favor"] == 14000
    assert (await dueno.post(url, json={**datos, "monto_centavos": 500})).status_code == 422
    assert (await dueno.post(url, json={**datos, "referencia": "DEV-2", "monto_centavos": 14001})).status_code == 409
    await sin_errores(mesa)


async def test_no_se_cierra_con_saldo_a_favor_sin_decision_del_dueno(mesa, mesero, dueno):  # noqa: F811
    await efectivo(mesero, mesa, "ana")
    await efectivo(mesero, mesa, "beto")
    pizza = await item_de(mesa, "pizza")
    await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "no la quiso"})
    cerrar = f"/api/mesero/sesiones/{mesa['sesion']}/cerrar"
    r = await mesero.post(cerrar, json={})
    assert r.status_code == 409 and "saldo a favor" in r.json()["detail"]
    assert (await mesero.post(f"/api/panel/sesiones/{mesa['sesion']}/conservar-credito", json={"motivo": "lo usa mañana"})).status_code == 403
    r = await dueno.post(f"/api/panel/sesiones/{mesa['sesion']}/conservar-credito", json={"motivo": "lo usa en su próxima visita"})
    assert r.json()["saldo_a_favor"] == {mesa["ana_id"]: 24000}
    assert (await mesero.post(cerrar, json={})).status_code == 200


async def test_devolver_todo_permite_cerrar(mesa, mesero, dueno):  # noqa: F811
    await efectivo(mesero, mesa, "ana")
    await efectivo(mesero, mesa, "beto")
    pizza = await item_de(mesa, "pizza")
    await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "no la quiso"})
    await dueno.post(f"/api/panel/sesiones/{mesa['sesion']}/devoluciones",
                     json={"comensal_id": mesa["ana_id"], "monto_centavos": 24000, "referencia": "DEV-9", "motivo": "efectivo"})
    assert (await mesero.post(f"/api/mesero/sesiones/{mesa['sesion']}/cerrar", json={})).status_code == 200


async def test_reabrir_con_motivo_dentro_de_30_minutos(mesa, mesero):  # noqa: F811
    await mesero.post(f"/api/mesero/sesiones/{mesa['sesion']}/cerrar", json={"motivo": "se fueron sin pagar"})
    url = f"/api/mesero/sesiones/{mesa['sesion']}/reabrir"
    assert (await mesero.post(url, json={"motivo": " "})).status_code == 422
    r = await mesero.post(url, json={"motivo": "regresaron a pagar"})
    assert r.status_code == 200 and r.json()["estado"] == "abierta"
    assert (await mesero.post(url, json={"motivo": "otra vez"})).status_code == 409  # ya está abierta


async def test_no_se_reabre_tarde_ni_si_la_mesa_ya_tiene_otra_cuenta(app, datos, mesa, mesero):  # noqa: F811
    await mesero.post(f"/api/mesero/sesiones/{mesa['sesion']}/cerrar", json={"motivo": "cerrada"})
    url = f"/api/mesero/sesiones/{mesa['sesion']}/reabrir"
    async with cliente(app) as nuevo:
        await unir(nuevo, datos, "Carla")  # la mesa ya tiene a otra persona
    assert (await mesero.post(url, json={"motivo": "error"})).status_code == 409
    async with db.fabrica()() as s:
        await s.execute(text("UPDATE sesion_mesa SET estado = 'cerrada', cerrada_en = now() - interval '31 minutes'"))
        await s.commit()
    r = await mesero.post(url, json={"motivo": "error"})
    assert r.status_code == 409 and "30 minutos" in r.json()["detail"]


async def test_bandeja_muestra_saldos_y_pey_no_regresa_llaves(mesa, mesero, dueno):  # noqa: F811
    await efectivo(mesero, mesa, "ana")
    pizza = await item_de(mesa, "pizza")
    await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "fría"})
    saldos = (await dueno.get("/api/panel/bandeja")).json()["saldos_a_favor"]
    assert [(x["alias"], x["monto_centavos"]) for x in saldos] == [("Ana", 24000)]
    r = await dueno.put("/api/panel/pey", json={"api_key": "sk_live_secreta_123", "vigencia_qr_s": 900})
    estado = (await dueno.get("/api/panel/pey")).json()
    assert estado["conectado"] and estado["vigencia_qr_s"] == 900 and "sk_live" not in r.text + str(estado)


async def test_autorizar_un_credito_no_autoriza_los_que_vengan_despues(mesa, mesero, dueno):  # noqa: F811
    await efectivo(mesero, mesa, "ana")
    await efectivo(mesero, mesa, "beto")
    cerrar = f"/api/mesero/sesiones/{mesa['sesion']}/cerrar"
    conservar = f"/api/panel/sesiones/{mesa['sesion']}/conservar-credito"
    tacos = await item_de(mesa, "tacos")
    await mesero.post(f"/api/mesero/items/{tacos['id']}/cancelar", json={"motivo": "fríos"})
    assert (await dueno.post(conservar, json={"motivo": "lo usa mañana"})).json()["saldo_a_favor"] == {mesa["beto_id"]: 8500}
    pizza = await item_de(mesa, "pizza")
    await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "no la quiso"})
    assert (await mesero.post(cerrar, json={})).status_code == 409  # los $240 de Ana nadie los autorizó
    await dueno.post(conservar, json={"motivo": "también lo usa mañana"})
    assert (await mesero.post(cerrar, json={})).status_code == 200

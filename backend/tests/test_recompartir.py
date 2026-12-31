"""Cambiar quién paga un platillo: sin errores 500, sin cargarle consumo a nadie y sin duplicar altas."""

import uuid

import pytest

from tests.conftest import cliente
from tests.test_barrido_aislado import sql
from tests.test_cobro_codi import cuenta, mesa, pagar, simulado  # noqa: F401
from tests.test_cobro_mesero import mesero  # noqa: F401
from tests.test_conciliacion import conectado, idc_de, mandar  # noqa: F401
from tests.test_pedidos import porciones, unir


async def snap(m, quien="ana"):
    return (await m[quien].get(f"/api/sesiones/{m['sesion']}")).json()


async def item(m, nombre="pizza"):
    return next(i for r in (await snap(m))["rondas"] for i in r["items"] if i["nombre"] == nombre)


def partes(*ids):
    return [{"comensal_id": i} for i in ids]


async def repartir(m, quien, item_id, *ids):
    return await m[quien].put(f"/api/sesiones/{m['sesion']}/items/{item_id}/participantes", json=partes(*ids))


async def del_mesero(mesero, m, item_id, *ids):  # noqa: F811
    return await mesero.put(f"/api/mesero/sesiones/{m['sesion']}/items/{item_id}/participantes", json=partes(*ids))


# --- porciones que ya tuvieron un cobro ------------------------------------------------------------


async def test_reasignar_despues_de_un_cobro_cancelado_y_que_luego_se_pague(conectado, mesero):  # noqa: F811
    m = conectado
    pago = (await pagar(m, "ana")).json()
    idc = idc_de(m, pago["id"])
    await m["ana"].post(f"/api/sesiones/{m['sesion']}/pagos/{pago['id']}/cancelar")
    pizza = await item(m)
    r = await del_mesero(mesero, m, pizza["id"], m["beto_id"])
    assert r.status_code == 200, r.text
    assert porciones(r.json(), pizza["id"]) == {m["beto_id"]: 24000}

    evento = simulado(m).simular_pago(idc)  # el QR cancelado se paga de todos modos
    assert (await mandar(m, evento)).json()["resultado"] == "pagado"
    c = await cuenta(m)
    assert c["saldo_a_favor"] == {m["ana_id"]: 24000} and c["pagado_centavos"] == 0


async def test_quien_vuelve_a_un_platillo_recupera_su_misma_porcion(mesa, mesero):  # noqa: F811
    pizza = await item(mesa)
    original = pizza["porciones"][0]["id"]
    await del_mesero(mesero, mesa, pizza["id"], mesa["beto_id"])
    r = await del_mesero(mesero, mesa, pizza["id"], mesa["ana_id"], mesa["beto_id"])
    assert porciones(r.json(), pizza["id"]) == {mesa["ana_id"]: 12000, mesa["beto_id"]: 12000}
    assert original in {p["id"] for p in (await item(mesa))["porciones"]}


async def test_no_se_quita_a_quien_ya_pago(mesa, mesero):  # noqa: F811
    await mesero.post(f"/api/mesero/sesiones/{mesa['sesion']}/pagos", json={
        "metodo": "efectivo", "opcion": "mis_platillos", "pagador_id": mesa["ana_id"], "operacion_id": str(uuid.uuid4())})
    pizza = await item(mesa)
    r = await del_mesero(mesero, mesa, pizza["id"], mesa["beto_id"])
    assert r.status_code == 409 and mesa["ana_id"] not in r.json()["detail"]  # se explica sin ids internos


# --- cada quien decide sobre lo suyo ---------------------------------------------------------------


async def test_pasarle_mi_consumo_a_otro_queda_como_propuesta(mesa):  # noqa: F811
    pizza = await item(mesa)
    r = await repartir(mesa, "ana", pizza["id"], mesa["beto_id"])
    assert r.status_code == 202
    assert porciones(r.json(), pizza["id"]) == {mesa["ana_id"]: 24000}
    [p] = r.json()["propuestas"]
    assert (p["item_id"], p["propuesta_por"], p["por_aceptar"]) == (pizza["id"], mesa["ana_id"], [mesa["beto_id"]])
    assert p["montos"] == {mesa["beto_id"]: 24000}


async def test_aceptar_aplica_el_reparto(mesa):  # noqa: F811
    pizza = await item(mesa)
    [p] = (await repartir(mesa, "ana", pizza["id"], mesa["ana_id"], mesa["beto_id"])).json()["propuestas"]
    url = f"/api/sesiones/{mesa['sesion']}/propuestas/{p['id']}"
    assert (await mesa["ana"].post(f"{url}/aceptar")).status_code == 403  # no la acepta quien la hizo
    r = await mesa["beto"].post(f"{url}/aceptar")
    assert r.status_code == 200 and r.json()["propuestas"] == []
    assert porciones(r.json(), pizza["id"]) == {mesa["ana_id"]: 12000, mesa["beto_id"]: 12000}
    assert (await mesa["beto"].post(f"{url}/aceptar")).status_code == 409


async def test_rechazar_no_cambia_nada(mesa):  # noqa: F811
    pizza = await item(mesa)
    [p] = (await repartir(mesa, "ana", pizza["id"], mesa["beto_id"])).json()["propuestas"]
    r = await mesa["beto"].post(f"/api/sesiones/{mesa['sesion']}/propuestas/{p['id']}/rechazar")
    assert r.json()["propuestas"] == [] and porciones(r.json(), pizza["id"]) == {mesa["ana_id"]: 24000}


async def test_quien_la_hizo_puede_retirarla(mesa):  # noqa: F811
    pizza = await item(mesa)
    [p] = (await repartir(mesa, "ana", pizza["id"], mesa["beto_id"])).json()["propuestas"]
    r = await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/propuestas/{p['id']}/rechazar")
    assert r.status_code == 200 and r.json()["propuestas"] == []


async def test_sumarme_a_un_platillo_es_inmediato(mesa):  # noqa: F811
    pizza = await item(mesa)
    r = await repartir(mesa, "beto", pizza["id"], mesa["ana_id"], mesa["beto_id"])
    assert r.status_code == 200 and porciones(r.json(), pizza["id"])[mesa["beto_id"]] == 12000


async def test_salirme_necesita_que_acepte_quien_pagaria_mas(mesa, mesero):  # noqa: F811
    pizza = await item(mesa)
    await del_mesero(mesero, mesa, pizza["id"], mesa["ana_id"], mesa["beto_id"])
    r = await repartir(mesa, "beto", pizza["id"], mesa["ana_id"])
    assert r.status_code == 202 and r.json()["propuestas"][0]["por_aceptar"] == [mesa["ana_id"]]


async def test_a_quien_no_tiene_celular_lo_reparte_el_mesero(mesa, mesero):  # noqa: F811
    r = await mesero.post(f"/api/mesero/sesiones/{mesa['sesion']}/comensales", json={"alias": "Abuela"})
    pizza = await item(mesa)
    r2 = await repartir(mesa, "ana", pizza["id"], r.json()["id"])
    assert r2.status_code == 409 and "Abuela" in r2.json()["detail"] and "mesero" in r2.json()["detail"]
    assert (await del_mesero(mesero, mesa, pizza["id"], r.json()["id"])).status_code == 200


async def test_dos_personas_afectadas_tienen_que_aceptar(app, datos, mesa):  # noqa: F811
    async with cliente(app) as carla:
        c = (await unir(carla, datos, "Carla"))["yo"]
        pizza = await item(mesa)
        [p] = (await repartir(mesa, "ana", pizza["id"], mesa["beto_id"], c)).json()["propuestas"]
        url = f"/api/sesiones/{mesa['sesion']}/propuestas/{p['id']}/aceptar"
        r = await mesa["beto"].post(url)
        assert r.json()["propuestas"][0]["por_aceptar"] == [c] and porciones(r.json(), pizza["id"]) == {mesa["ana_id"]: 24000}
        r = await carla.post(url)
        assert porciones(r.json(), pizza["id"]) == {mesa["beto_id"]: 12000, c: 12000}


async def test_una_propuesta_se_cae_si_el_reparto_cambia_antes(mesa, mesero):  # noqa: F811
    pizza = await item(mesa)
    await repartir(mesa, "ana", pizza["id"], mesa["beto_id"])
    r = await del_mesero(mesero, mesa, pizza["id"], mesa["ana_id"], mesa["beto_id"])
    assert r.json()["propuestas"] == []
    await repartir(mesa, "ana", pizza["id"], mesa["beto_id"])
    r = await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "se quemó"})
    assert r.json()["propuestas"] == []


async def test_si_ana_paga_antes_de_que_beto_acepte_no_se_mueve_lo_pagado(mesa, mesero):  # noqa: F811
    pizza = await item(mesa)
    [p] = (await repartir(mesa, "ana", pizza["id"], mesa["beto_id"])).json()["propuestas"]
    await mesero.post(f"/api/mesero/sesiones/{mesa['sesion']}/pagos", json={
        "metodo": "efectivo", "opcion": "mis_platillos", "pagador_id": mesa["ana_id"], "operacion_id": str(uuid.uuid4())})
    r = await mesa["beto"].post(f"/api/sesiones/{mesa['sesion']}/propuestas/{p['id']}/aceptar")
    assert r.status_code == 409
    assert porciones(await snap(mesa), pizza["id"]) == {mesa["ana_id"]: 24000}


async def test_otra_persona_no_puede_encimar_su_propuesta(mesa, mesero):  # noqa: F811
    pizza = await item(mesa)
    await del_mesero(mesero, mesa, pizza["id"], mesa["ana_id"], mesa["beto_id"])
    await repartir(mesa, "ana", pizza["id"], mesa["beto_id"])
    assert (await repartir(mesa, "beto", pizza["id"], mesa["ana_id"])).status_code == 409
    assert (await repartir(mesa, "ana", pizza["id"], mesa["beto_id"])).status_code == 202  # la mía sí la cambio
    assert len((await snap(mesa))["propuestas"]) == 1


async def test_en_el_carrito_se_sigue_repartiendo_directo(mesa, menu):  # noqa: F811
    r = await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/items", json={"platillo_id": menu["guacamole"]})
    assert (await repartir(mesa, "ana", r.json()["carrito"][0]["id"], mesa["ana_id"], mesa["beto_id"])).status_code == 200


# --- altas repetidas -------------------------------------------------------------------------------


async def test_el_mismo_envio_dos_veces_agrega_un_platillo(mesa, menu):  # noqa: F811
    url = f"/api/sesiones/{mesa['sesion']}/items"
    datos = {"platillo_id": menu["guacamole"], "cliente_item_id": "alta-0001"}
    a, b = await mesa["ana"].post(url, json=datos), await mesa["ana"].post(url, json=datos)
    assert (a.status_code, b.status_code) == (201, 200)
    assert len(b.json()["carrito"]) == 1
    assert (await mesa["ana"].post(url, json={**datos, "platillo_id": menu["tacos"]})).status_code == 422


@pytest.mark.parametrize("malo", ["extraño", "repetido"])
async def test_un_participante_invalido_no_deja_el_platillo_a_medias(app, datos, mesa, menu, malo):  # noqa: F811
    async with cliente(app) as otro:
        o = (await unir(otro, datos, "Otro", i=1))["yo"]
    quienes = partes(mesa["ana_id"], o if malo == "extraño" else mesa["ana_id"])
    r = await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/items", json={"platillo_id": menu["guacamole"], "participantes": quienes})
    assert r.status_code == 422
    assert (await snap(mesa))["carrito"] == []
    assert (await sql("SELECT count(*) FROM item WHERE ronda_id IS NULL")).scalar_one() == 0

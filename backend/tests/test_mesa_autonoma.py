"""La mesa se cobra sola: cada quien acepta su parte y el mesero solo confirma el cierre."""

import asyncio
import uuid

import pytest
import pytest_asyncio

from tests.conftest import configurar
from tests.test_barrido_aislado import sql
from tests.test_cobro_codi import mesa, pagar  # noqa: F401
from tests.test_cobro_mesero import mesero  # noqa: F401
from tests.test_division import acordar, efectivo, precio, snap


@pytest_asyncio.fixture
async def autonoma(mesa):  # noqa: F811
    await configurar(mesa_autonoma=True)
    return mesa


async def responder(m, quien, personas, acepta=True):
    return await m[quien].post(f"/api/sesiones/{m['sesion']}/division/respuesta", json={"personas": personas, "acepta": acepta})


async def simular(m, quien, pago_id):
    r = await m[quien].post(f"/api/dev/pagos/{pago_id}/simular")
    assert r.status_code == 200, r.text


async def codi(m, quien, opcion="dividir"):
    r = await pagar(m, quien, opcion)
    assert r.status_code == 201, r.text
    return r.json()


async def todo_en_efectivo(mesero, m, quien="ana"):  # noqa: F811
    r = await mesero.post(f"/api/mesero/sesiones/{m['sesion']}/pagos", json={
        "metodo": "efectivo", "opcion": "toda_la_cuenta", "pagador_id": m[f"{quien}_id"], "operacion_id": str(uuid.uuid4()),
    })
    assert r.status_code == 201, r.text


async def avisos():
    return (await sql("SELECT count(*) FROM evento WHERE tipo = 'sesion.pagada'")).scalar_one()


async def pedir(m, quien, platillo):
    url = f"/api/sesiones/{m['sesion']}"
    assert (await m[quien].post(f"{url}/items", json={"platillo_id": platillo})).status_code == 201
    assert (await m[quien].post(f"{url}/rondas")).status_code == 201


# --- Apagada ---


async def test_apagada_no_cambia_nada(mesa, mesero):  # noqa: F811
    await acordar(mesa, 2)
    assert "respuestas" not in (await snap(mesa))["division"]
    assert (await responder(mesa, "beto", 2)).status_code == 409
    await todo_en_efectivo(mesero, mesa)
    s = await snap(mesa)
    assert s["cuenta"]["saldo_centavos"] == 0 and s["pagada_en"] is None and await avisos() == 0


async def test_solo_el_dueno_la_enciende(mesero, dueno):  # noqa: F811
    assert (await dueno.get("/api/panel/config")).json()["ajustes"]["mesa_autonoma"] is False
    assert (await mesero.patch("/api/panel/ajustes", json={"mesa_autonoma": True})).status_code == 403
    assert (await dueno.patch("/api/panel/ajustes", json={"mesa_autonoma": True})).status_code == 200
    assert (await dueno.get("/api/panel/config")).json()["ajustes"]["mesa_autonoma"] is True


# --- Aceptar ---


async def test_quien_propone_ya_acepto_y_los_demas_responden(autonoma):
    m = autonoma
    await acordar(m, 2)
    assert (await snap(m))["division"]["respuestas"] == {m["ana_id"]: True}
    r = await responder(m, "beto", 2)
    assert r.status_code == 200 and r.json()["division"]["respuestas"] == {m["ana_id"]: True, m["beto_id"]: True}


async def test_repetir_la_respuesta_no_avisa_dos_veces(autonoma):
    await acordar(autonoma, 2)
    primera = (await responder(autonoma, "beto", 2)).json()["version"]
    assert (await responder(autonoma, "beto", 2)).json()["version"] == primera


async def test_si_cambia_el_numero_hay_que_volver_a_aceptar(autonoma):
    m = autonoma
    await acordar(m, 4)
    await responder(m, "beto", 4)
    await acordar(m, 3)
    assert (await snap(m))["division"]["respuestas"] == {m["ana_id"]: True}
    r = await responder(m, "beto", 4)  # su pantalla todavía mostraba 4
    assert r.status_code == 409 and "cambió" in r.json()["detail"]
    assert m["beto_id"] not in (await snap(m))["division"]["respuestas"]


async def test_no_aceptar_no_bloquea_a_nadie(autonoma):
    m = autonoma
    await acordar(m, 2)
    assert (await responder(m, "beto", 2, acepta=False)).json()["division"]["respuestas"][m["beto_id"]] is False
    assert (await codi(m, "ana"))["monto_consumo_centavos"] == 16250
    assert (await pagar(m, "beto", "otra_cantidad", monto=100)).status_code == 201


async def test_quien_paga_su_parte_ya_acepto(autonoma):
    m = autonoma
    await acordar(m, 2)
    await responder(m, "beto", 2, acepta=False)
    await codi(m, "beto")
    assert (await snap(m))["division"]["respuestas"][m["beto_id"]] is True


async def test_sin_division_o_desde_otra_mesa_no_se_responde(app, datos, autonoma):
    from tests.conftest import cliente
    from tests.test_pedidos import unir

    assert (await responder(autonoma, "beto", 2)).status_code == 409
    await acordar(autonoma, 2)
    async with cliente(app) as otro:
        await unir(otro, datos, "Otro", i=1)
        r = await otro.post(f"/api/sesiones/{autonoma['sesion']}/division/respuesta", json={"personas": 2, "acepta": True})
        assert r.status_code == 403


# --- La mesa queda pagada ---


async def test_pagan_en_desorden_y_se_avisa_una_vez(autonoma, mesero):  # noqa: F811
    m = autonoma
    await acordar(m, 3)
    ana, beto = await codi(m, "ana"), await codi(m, "beto")
    await simular(m, "beto", beto["id"])
    await efectivo(mesero, m)  # la tercera persona paga en efectivo antes que Ana
    assert (await snap(m))["pagada_en"] is None and await avisos() == 0
    await simular(m, "ana", ana["id"])
    s = await snap(m)
    assert s["cuenta"]["saldo_centavos"] == 0 and s["pagada_en"] and await avisos() == 1
    await simular(m, "ana", ana["id"])  # el banco repite el aviso
    assert await avisos() == 1


async def test_dos_ultimos_pagos_a_la_vez_avisan_una_vez(autonoma):
    m = autonoma
    await acordar(m, 2)
    ana, beto = await codi(m, "ana"), await codi(m, "beto")
    await asyncio.gather(simular(m, "ana", ana["id"]), simular(m, "beto", beto["id"]))
    assert (await snap(m))["pagada_en"] and await avisos() == 1


async def test_una_mesa_sin_consumo_no_esta_pagada(autonoma, mesero):  # noqa: F811
    await sql("UPDATE item SET cancelado = true")
    await mesero.post(f"/api/mesero/sesiones/{autonoma['sesion']}/codigo")  # cualquier cambio la vuelve a revisar
    assert (await snap(autonoma))["cuenta"]["consumo_centavos"] == 0
    assert (await snap(autonoma))["pagada_en"] is None and await avisos() == 0


async def test_si_piden_algo_mas_deja_de_estar_pagada(autonoma, mesero, menu):  # noqa: F811
    m = autonoma
    await todo_en_efectivo(mesero, m)
    assert (await snap(m))["pagada_en"]
    url = f"/api/sesiones/{m['sesion']}"
    await m["beto"].post(f"{url}/items", json={"platillo_id": menu["guacamole"]})
    assert (await snap(m))["pagada_en"] is None  # todavía en el carrito
    await m["beto"].post(f"{url}/rondas")
    assert (await snap(m))["pagada_en"] is None and await avisos() == 1
    await todo_en_efectivo(mesero, m, "beto")
    assert (await snap(m))["pagada_en"] and await avisos() == 2


async def test_un_pago_en_revision_no_deja_dar_la_mesa_por_pagada(autonoma, mesero):  # noqa: F811
    m = autonoma
    pago = await codi(m, "beto", "mis_platillos")
    await sql("UPDATE pago SET estado = 'en_revision' WHERE id = :i", i=uuid.UUID(pago["id"]))
    await todo_en_efectivo(mesero, m)
    s = await snap(m)
    assert s["cuenta"]["saldo_centavos"] == 0 and s["pagada_en"] is None


async def test_un_pago_tardio_no_avisa_otra_vez_y_queda_a_favor(autonoma, mesero):  # noqa: F811
    m = autonoma
    pago = await codi(m, "beto", "mis_platillos")
    r = await m["beto"].post(f"/api/sesiones/{m['sesion']}/pagos/{pago['id']}/cancelar")
    assert r.json()["estado"] == "cancelado"
    await todo_en_efectivo(mesero, m)
    await simular(m, "beto", pago["id"])  # pagó el QR que ya se había cancelado
    s = await snap(m)
    assert s["cuenta"]["saldo_a_favor"] == {m["beto_id"]: 8500} and s["pagada_en"] and await avisos() == 1
    cerrar = await mesero.post(f"/api/mesero/sesiones/{m['sesion']}/cerrar", json={})
    assert cerrar.status_code == 409 and "saldo a favor" in cerrar.json()["detail"]


async def test_si_alguien_se_va_los_demas_cubren_su_parte(autonoma, mesero):  # noqa: F811
    m = autonoma
    await precio(50000)
    await acordar(m, 4)
    ana = await codi(m, "ana")
    await simular(m, "ana", ana["id"])
    assert (await acordar(m, 3, "beto")).json()["division"]["respuestas"] == {m["ana_id"]: True, m["beto_id"]: True}
    assert [await efectivo(mesero, m, "beto") for _ in range(2)] == [18750, 18750]
    assert (await snap(m))["pagada_en"]


async def test_un_platillo_agregado_con_cobros_en_curso(autonoma, mesero, menu):  # noqa: F811
    m = autonoma
    await precio(50000)
    await acordar(m, 4)
    ana = await codi(m, "ana")
    await pedir(m, "beto", menu["guacamole"])
    assert (await m["ana"].get(f"/api/sesiones/{m['sesion']}/pagos/{ana['id']}")).json()["total_centavos"] == 12500
    await simular(m, "ana", ana["id"])
    assert (await snap(m))["pagada_en"] is None
    assert [await efectivo(mesero, m, "beto") for _ in range(3)] == [15500] * 3
    assert (await snap(m))["pagada_en"] and await avisos() == 1


@pytest.mark.parametrize("quien", ["ana", "beto"])
async def test_el_mesero_cierra_y_puede_reabrir(autonoma, mesero, quien):  # noqa: F811
    m = autonoma
    await todo_en_efectivo(mesero, m, quien)
    piso = (await mesero.get("/api/mesero/mesas")).json()
    assert next(x for x in piso if x["sesion"])["sesion"]["pagada_en"]
    assert (await mesero.post(f"/api/mesero/sesiones/{m['sesion']}/cerrar", json={})).status_code == 200
    r = await mesero.post(f"/api/mesero/sesiones/{m['sesion']}/reabrir", json={"motivo": "Se cerró por error"})
    assert r.status_code == 200 and (await snap(m))["pagada_en"] and await avisos() == 1


async def test_al_apagarla_deja_de_mostrarse(autonoma, mesero):  # noqa: F811
    await todo_en_efectivo(mesero, autonoma)
    await configurar(mesa_autonoma=False)
    assert (await snap(autonoma))["pagada_en"] is None


async def test_el_celular_sabe_si_puede_proponer(autonoma, datos):
    url = f"/api/mesas/{datos['mesas'][0].qr_token}"
    assert (await autonoma["ana"].get(url)).json()["mesa_autonoma"] is True
    await configurar(mesa_autonoma=False)
    assert (await autonoma["ana"].get(url)).json()["mesa_autonoma"] is False

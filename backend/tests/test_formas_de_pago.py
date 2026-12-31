"""Efectivo, tarjeta, celular en la terminal y transferencia: el comensal avisa y el personal confirma que recibió el dinero."""

import asyncio
import uuid

import pytest
from sqlalchemy import text

from app import db
from tests.conftest import cliente, configurar
from tests.test_cobro_codi import cuenta, mesa, pagar  # noqa: F401
from tests.test_mesa_autonoma import autonoma  # noqa: F401

CLABE = "032180000118359719"  # el ejemplo público que usan los validadores: no es de nadie


def pedir(m, quien, forma="efectivo", opcion="mis_platillos", **extra):
    return m[quien].post(f"/api/sesiones/{m['sesion']}/cobro-en-mesa", json={"forma": forma, "opcion": opcion, **extra})


def cobrar(mesero, solicitud, **extra):
    return mesero.post(f"/api/mesero/solicitudes/{solicitud['id']}/cobrar", json={"total_centavos": solicitud["total_centavos"], **extra})


async def ver(m, quien="ana"):
    return (await m[quien].get(f"/api/sesiones/{m['sesion']}")).json()


async def con_spei(dueno, **cambios):
    datos = {"clabe": CLABE, "banco": "Banco de prueba", "titular": "Fonda de prueba", **cambios}
    return await dueno.put("/api/panel/formas-pago", json={"efectivo": True, "tarjeta": True, "wallet": True, "spei": datos})


async def test_avisar_no_cuenta_como_pago_hasta_que_el_mesero_confirma(mesa, mesero):  # noqa: F811
    r = await pedir(mesa, "ana", propina_porcentaje=10)
    assert r.status_code == 201, r.text
    [s] = r.json()["solicitudes"]
    assert (s["comensal_id"], s["forma"], s["total_centavos"]) == (mesa["ana_id"], "efectivo", 26400)
    antes = await cuenta(mesa)
    assert (antes["pagado_centavos"], antes["reservado_centavos"]) == (0, 0)

    r = await cobrar(mesero, s)
    assert r.status_code == 201, r.text
    pago = r.json()["pago"]
    assert (pago["metodo"], pago["estado"], pago["total_centavos"], pago["propina_centavos"]) == ("efectivo", "pagado", 26400, 2400)
    despues = await ver(mesa)
    assert despues["solicitudes"] == [] and despues["cuenta"]["pagado_centavos"] == 24000


@pytest.mark.parametrize("forma", ["tarjeta", "wallet"])
async def test_en_la_terminal_hace_falta_el_folio_del_voucher(mesa, mesero, forma):  # noqa: F811
    [s] = (await pedir(mesa, "ana", forma)).json()["solicitudes"]
    assert (await cobrar(mesero, s)).status_code == 422
    r = await cobrar(mesero, s, referencia="VOU-1")
    assert r.status_code == 201 and r.json()["pago"]["metodo"] == "terminal"


async def test_transferencia_con_los_datos_del_restaurante(mesa, mesero, dueno, datos):  # noqa: F811
    url = f"/api/mesas/{datos['mesas'][0].qr_token}"
    assert (await mesa["ana"].get(url)).json()["formas"]["spei"] is None
    assert (await pedir(mesa, "ana", "spei")).status_code == 409  # el dueño todavía no pone su cuenta
    assert (await con_spei(dueno)).status_code == 200
    assert (await mesa["ana"].get(url)).json()["formas"]["spei"] == {"clabe": CLABE, "banco": "Banco de prueba", "titular": "Fonda de prueba"}
    [s] = (await pedir(mesa, "ana", "spei")).json()["solicitudes"]
    assert (await cobrar(mesero, s)).status_code == 422  # sin folio no se puede buscar en el banco
    r = await cobrar(mesero, s, referencia="RASTREO1")
    assert r.status_code == 201 and r.json()["pago"]["metodo"] == "spei"


async def test_el_mesero_tambien_registra_una_transferencia_sin_aviso(mesa, mesero):  # noqa: F811
    url = f"/api/mesero/sesiones/{mesa['sesion']}/pagos"
    cobro = {"metodo": "spei", "opcion": "mis_platillos", "pagador_id": mesa["ana_id"], "operacion_id": str(uuid.uuid4())}
    assert (await mesero.post(url, json=cobro)).status_code == 422
    assert (await mesero.post(url, json={**cobro, "referencia": "RASTREO2"})).json()["pago"]["metodo"] == "spei"


async def test_dos_toques_a_la_vez_cobran_una_vez(mesa, mesero):  # noqa: F811
    [s] = (await pedir(mesa, "ana")).json()["solicitudes"]
    a, b = await asyncio.gather(cobrar(mesero, s), cobrar(mesero, s))
    assert sorted((a.status_code, b.status_code)) == [200, 201]
    assert a.json()["pago"]["id"] == b.json()["pago"]["id"]
    assert (await cuenta(mesa))["pagado_centavos"] == 24000


async def test_si_la_cuenta_cambio_el_mesero_ve_el_total_nuevo_antes_de_cobrar(mesa, mesero):  # noqa: F811
    [s] = (await pedir(mesa, "ana", opcion="toda_la_cuenta")).json()["solicitudes"]
    assert s["total_centavos"] == 32500
    assert (await pagar(mesa, "beto")).status_code == 201  # Beto aparta lo suyo mientras llega el mesero
    r = await cobrar(mesero, s)
    assert r.status_code == 409 and "$240.00" in r.json()["detail"]
    assert (await cuenta(mesa))["pagado_centavos"] == 0
    [s] = (await ver(mesa))["solicitudes"]
    assert s["total_centavos"] == 24000
    assert (await cobrar(mesero, s)).status_code == 201


async def test_cambiar_de_forma_reemplaza_el_aviso(mesa, mesero):  # noqa: F811
    [viejo] = (await pedir(mesa, "ana")).json()["solicitudes"]
    [nuevo] = (await pedir(mesa, "ana", "tarjeta")).json()["solicitudes"]
    assert nuevo["forma"] == "tarjeta" and nuevo["id"] != viejo["id"]
    assert (await cobrar(mesero, viejo)).status_code == 409
    r = await mesa["ana"].delete(f"/api/sesiones/{mesa['sesion']}/cobro-en-mesa")
    assert r.status_code == 200 and r.json()["solicitudes"] == []
    assert (await cobrar(mesero, nuevo, referencia="V")).status_code == 409
    assert (await cuenta(mesa))["pagado_centavos"] == 0


async def test_pagar_con_codi_retira_el_aviso(mesa):  # noqa: F811
    await pedir(mesa, "ana")
    assert (await pagar(mesa, "ana")).status_code == 201
    assert (await ver(mesa))["solicitudes"] == []


async def test_el_cobro_normal_del_mesero_tambien_lo_atiende(mesa, mesero):  # noqa: F811
    await pedir(mesa, "ana")
    await pedir(mesa, "beto")
    cobro = {"metodo": "efectivo", "opcion": "mis_platillos", "pagador_id": mesa["ana_id"], "operacion_id": str(uuid.uuid4())}
    assert (await mesero.post(f"/api/mesero/sesiones/{mesa['sesion']}/pagos", json=cobro)).status_code == 201
    assert [s["comensal_id"] for s in (await ver(mesa))["solicitudes"]] == [mesa["beto_id"]]


async def test_nadie_avisa_ni_cobra_en_mesa_ajena(app, mesa, cocina, datos):  # noqa: F811
    [s] = (await pedir(mesa, "ana")).json()["solicitudes"]
    async with cliente(app) as otro:
        assert (await otro.post(f"/api/sesiones/{mesa['sesion']}/cobro-en-mesa", json={"forma": "efectivo", "opcion": "mis_platillos"})).status_code == 403
        assert (await cobrar(otro, s)).status_code == 401
    assert (await cobrar(cocina, s)).status_code == 403
    r = await mesa["beto"].delete(f"/api/sesiones/{mesa['sesion']}/cobro-en-mesa")
    assert [x["id"] for x in r.json()["solicitudes"]] == [s["id"]]  # Beto no quita el de Ana


async def test_el_mesero_quita_un_aviso_sin_tocar_el_dinero(mesa, mesero):  # noqa: F811
    [s] = (await pedir(mesa, "ana")).json()["solicitudes"]
    r = await mesero.post(f"/api/mesero/solicitudes/{s['id']}/descartar")
    assert r.status_code == 200 and r.json()["solicitudes"] == []
    assert (await cuenta(mesa))["pagado_centavos"] == 0


async def test_sin_nada_por_pagar_no_se_avisa(mesa, mesero):  # noqa: F811
    [s] = (await pedir(mesa, "ana")).json()["solicitudes"]
    await cobrar(mesero, s)
    assert (await pedir(mesa, "ana")).status_code == 409


async def test_la_mesa_que_se_cobra_sola_queda_pagada_con_efectivo(autonoma, mesero):  # noqa: F811
    [s] = (await pedir(autonoma, "ana", opcion="toda_la_cuenta")).json()["solicitudes"]
    await cobrar(mesero, s)
    assert (await ver(autonoma))["pagada_en"]


# --- lo que elige el dueño ---


async def test_el_dueno_elige_que_se_ofrece(mesa, dueno, mesero, datos):  # noqa: F811
    url = f"/api/mesas/{datos['mesas'][0].qr_token}"
    formas = (await mesa["ana"].get(url)).json()["formas"]
    assert formas == {"codi": True, "efectivo": True, "tarjeta": True, "wallet": True, "spei": None}
    assert (await mesero.put("/api/panel/formas-pago", json={"efectivo": False})).status_code == 403
    r = await dueno.put("/api/panel/formas-pago", json={"efectivo": True, "tarjeta": True, "wallet": False, "spei": None})
    assert r.status_code == 200, r.text
    assert (await mesa["ana"].get(url)).json()["formas"]["wallet"] is False
    assert (await pedir(mesa, "ana", "wallet")).status_code == 409


async def test_codi_solo_se_ofrece_si_hay_como_cobrarlo(cfg, mesa, datos):  # noqa: F811
    import dataclasses

    from app.main import crear_app

    async with cliente(crear_app(dataclasses.replace(cfg, pey_modo="live", barrido_s=0))) as c:
        assert (await c.get(f"/api/mesas/{datos['mesas'][0].qr_token}")).json()["formas"]["codi"] is False


@pytest.mark.parametrize("clabe", ["032180000118359718", "0321800001183597", "0321800001183597AB"])
async def test_una_clabe_mal_escrita_no_se_guarda(dueno, clabe):
    r = await con_spei(dueno, clabe=clabe)
    assert r.status_code == 422
    assert (await dueno.get("/api/panel/formas-pago")).json()["spei"] is None


async def test_la_auditoria_no_copia_la_clabe(dueno):
    assert (await con_spei(dueno, clabe=" 0321 8000 0118 3597 19 ")).json()["spei"]["clabe"] == CLABE
    async with db.fabrica()() as s:
        filas = str((await s.execute(text("select antes, despues from auditoria where accion = 'formas_pago.actualizar'"))).all())
    assert "9719" in filas and CLABE not in filas


async def test_el_simulador_no_se_anuncia_en_la_mesa(mesa, datos):  # noqa: F811
    assert "simulado" not in (await mesa["ana"].get(f"/api/mesas/{datos['mesas'][0].qr_token}")).json()


async def test_las_formas_guardadas_a_medias_usan_lo_normal(mesa, datos):  # noqa: F811
    await configurar(formas_pago='{"efectivo": false}')
    formas = (await mesa["ana"].get(f"/api/mesas/{datos['mesas'][0].qr_token}")).json()["formas"]
    assert formas["efectivo"] is False and formas["tarjeta"] is True

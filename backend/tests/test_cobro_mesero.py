"""El mesero cobra en efectivo, terminal o con saldo a favor (diseño v2, 3.5)."""

import uuid

import pytest_asyncio
from sqlalchemy import text

from app import db
from tests.conftest import cliente
from tests.test_pedidos import unir


@pytest_asyncio.fixture
async def mesero(app, datos):
    async with cliente(app) as c:
        assert (await c.post("/api/auth/login", json={"email": "mesero@prueba.local", "password": "clave-mesero"})).status_code == 200
        yield c


@pytest_asyncio.fixture
async def cuenta(app, datos, menu):
    """Ana pidió una pizza de $240 y Beto tacos de $85; ya se mandaron a cocina."""
    async with cliente(app) as ana, cliente(app) as beto:
        s = await unir(ana, datos, "Ana")
        b = await unir(beto, datos, "Beto")
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"]})
        await beto.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["tacos"]})
        snap = (await ana.get(f"/api/sesiones/{s['id']}")).json()
        r = await ana.post(f"/api/sesiones/{s['id']}/rondas", headers={"If-Match": str(snap["version"])})
        assert r.status_code == 201, r.text
        return {"sesion": s["id"], "ana": s["yo"], "beto": b["yo"]}


def cobro(c, quien, **extra):
    return {"metodo": "efectivo", "opcion": "mis_platillos", "pagador_id": c[quien], "operacion_id": str(uuid.uuid4()), **extra}


async def test_efectivo_con_propina_y_doble_click(mesero, cuenta):
    url = f"/api/mesero/sesiones/{cuenta['sesion']}/pagos"
    datos = cobro(cuenta, "beto", propina_porcentaje=10)
    r = await mesero.post(url, json=datos)
    assert r.status_code == 201, r.text
    pago = r.json()["pago"]
    assert (pago["estado"], pago["monto_consumo_centavos"], pago["propina_centavos"], pago["total_centavos"]) == ("pagado", 8500, 850, 9350)
    assert r.json()["sesion"]["cuenta"]["pagado_centavos"] == 8500

    otra = await mesero.post(url, json=datos)  # el mesero apretó dos veces
    assert otra.status_code == 200 and otra.json()["pago"]["id"] == pago["id"]
    assert otra.json()["sesion"]["cuenta"]["pagado_centavos"] == 8500


async def test_terminal_pide_folio_del_voucher(mesero, cuenta):
    url = f"/api/mesero/sesiones/{cuenta['sesion']}/pagos"
    assert (await mesero.post(url, json=cobro(cuenta, "ana", metodo="terminal"))).status_code == 422
    r = await mesero.post(url, json=cobro(cuenta, "ana", metodo="terminal", referencia="VOU-123"))
    assert r.status_code == 201 and r.json()["pago"]["metodo"] == "terminal"


async def test_pagar_por_otro_y_cobrar_el_resto(mesero, cuenta):
    url = f"/api/mesero/sesiones/{cuenta['sesion']}/pagos"
    r = await mesero.post(url, json=cobro(cuenta, "ana", beneficiario_id=cuenta["beto"]))
    assert r.json()["pago"]["monto_consumo_centavos"] == 8500  # Ana pagó los tacos de Beto
    r = await mesero.post(url, json=cobro(cuenta, "ana", opcion="toda_la_cuenta"))
    assert r.json()["pago"]["monto_consumo_centavos"] == 24000
    assert r.json()["sesion"]["cuenta"]["saldo_centavos"] == 0
    assert (await mesero.post(url, json=cobro(cuenta, "ana", opcion="toda_la_cuenta"))).status_code == 409


async def test_no_se_cobra_a_alguien_de_otra_mesa(app, datos, mesero, cuenta):
    async with cliente(app) as otro:
        o = await unir(otro, datos, "Otro", i=1)
    r = await mesero.post(f"/api/mesero/sesiones/{cuenta['sesion']}/pagos", json={**cobro(cuenta, "ana"), "pagador_id": o["yo"]})
    assert r.status_code == 422


async def test_cocina_no_cobra(cocina, cuenta):
    r = await cocina.post(f"/api/mesero/sesiones/{cuenta['sesion']}/pagos", json=cobro(cuenta, "ana"))
    assert r.status_code == 403


async def dar_saldo(cuenta, quien, centavos):
    async with db.fabrica()() as s:
        await s.execute(
            text(
                "INSERT INTO movimiento_saldo (id, restaurante_id, sesion_id, comensal_id, tipo, monto_centavos) "
                "SELECT gen_random_uuid(), restaurante_id, id, :c, 'excedente_pago', :m FROM sesion_mesa WHERE id = :s"
            ),
            {"c": cuenta[quien], "m": centavos, "s": cuenta["sesion"]},
        )
        await s.commit()


async def test_pagar_con_saldo_a_favor(mesero, cuenta):
    await dar_saldo(cuenta, "ana", 30000)
    url = f"/api/mesero/sesiones/{cuenta['sesion']}/pagos"
    r = await mesero.post(url, json=cobro(cuenta, "ana", metodo="saldo"))
    assert r.status_code == 201, r.text
    assert r.json()["sesion"]["cuenta"]["saldo_a_favor"] == {cuenta["ana"]: 6000}


async def test_saldo_que_no_alcanza_o_con_propina_se_rechaza(mesero, cuenta):
    await dar_saldo(cuenta, "ana", 1000)
    url = f"/api/mesero/sesiones/{cuenta['sesion']}/pagos"
    assert (await mesero.post(url, json=cobro(cuenta, "ana", metodo="saldo"))).status_code == 409
    assert (await mesero.post(url, json=cobro(cuenta, "ana", metodo="saldo", opcion="otra_cantidad", monto=500, propina_monto=50))).status_code == 422
    r = await mesero.post(url, json=cobro(cuenta, "ana", metodo="saldo", opcion="otra_cantidad", monto=1000))
    assert r.status_code == 201 and r.json()["sesion"]["cuenta"]["saldo_a_favor"] == {}

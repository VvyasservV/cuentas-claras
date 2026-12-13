"""Cobro CoDi del comensal: reserva, QR, timeout de pey y cancelar consultando a pey (diseño v2, 3.1)."""

import asyncio
import uuid

import httpx
import pytest
import pytest_asyncio

from app.servicios.cobros import num_ref
from app.servicios.pey import PeyError
from tests.conftest import cliente
from tests.test_cobro_mesero import mesero  # noqa: F401  (fixture)
from tests.test_pedidos import unir


@pytest_asyncio.fixture
async def mesa(app, datos, menu):
    """Ana (pizza $240) y Beto (tacos $85) con su ronda ya en cocina; regresa sus clientes conectados."""
    async with cliente(app) as ana, cliente(app) as beto:
        s = await unir(ana, datos, "Ana")
        b = await unir(beto, datos, "Beto")
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"]})
        await beto.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["tacos"]})
        snap = (await ana.get(f"/api/sesiones/{s['id']}")).json()
        assert (await ana.post(f"/api/sesiones/{s['id']}/rondas", headers={"If-Match": str(snap["version"])})).status_code == 201
        yield {"sesion": s["id"], "ana": ana, "beto": beto, "ana_id": s["yo"], "beto_id": b["yo"], "app": app}


def pagar(m, quien, opcion="mis_platillos", llave=None, **extra):
    return m[quien].post(
        f"/api/sesiones/{m['sesion']}/pagos",
        json={"opcion": opcion, **extra},
        headers={"Idempotency-Key": llave or f"llave-{uuid.uuid4()}"},
    )


async def cuenta(m):
    return (await m["ana"].get(f"/api/sesiones/{m['sesion']}")).json()["cuenta"]


class PeyQueFalla:
    def __init__(self, error):
        self.error = error
        self.llamadas = 0

    async def crear_qr(self, *a, **k):
        self.llamadas += 1
        raise self.error

    async def transacciones_qr(self, idc):
        raise self.error

    async def transaccion(self, transaction_id):
        raise self.error


def usar_pey(m, cliente_pey):
    original = m["app"].state.pey_de
    m["app"].state.pey_de = lambda _r: cliente_pey
    return original


def simulado(m):
    return m["app"].state.pey_de(None)


async def test_qr_reserva_y_solo_lo_ve_quien_paga(mesa):
    r = await pagar(mesa, "ana", propina_porcentaje=10)
    assert r.status_code == 201, r.text
    pago = r.json()
    assert pago["estado"] == "pendiente" and pago["total_centavos"] == 26400 and pago["qr_string"]
    assert (await cuenta(mesa))["reservado_centavos"] == 24000
    ver = await mesa["ana"].get(f"/api/sesiones/{mesa['sesion']}/pagos/{pago['id']}")
    assert ver.json()["qr_string"] == pago["qr_string"]
    assert (await mesa["beto"].get(f"/api/sesiones/{mesa['sesion']}/pagos/{pago['id']}")).status_code == 404


async def test_misma_llave_no_pide_otro_qr(mesa):
    antes = len(simulado(mesa).cobros)
    a = await pagar(mesa, "ana", llave="llave-repetida")
    b = await pagar(mesa, "ana", llave="llave-repetida")
    assert a.json()["id"] == b.json()["id"] and len(simulado(mesa).cobros) == antes + 1
    otra = await pagar(mesa, "ana", llave="llave-repetida", opcion="toda_la_cuenta")
    assert otra.status_code == 422


async def test_sin_llave_es_422(mesa):
    r = await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/pagos", json={"opcion": "mis_platillos"})
    assert r.status_code == 422


async def test_cotizar_no_reserva(mesa):
    r = await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/pagos/cotizar", json={"opcion": "toda_la_cuenta", "propina_porcentaje": 10})
    assert r.json() == {"monto_consumo_centavos": 32500, "propina_centavos": 3250, "total_centavos": 35750}
    assert (await cuenta(mesa))["reservado_centavos"] == 0


async def test_timeout_de_pey_libera_y_el_reintento_funciona(mesa):
    original = usar_pey(mesa, PeyQueFalla(httpx.ReadTimeout("lento")))
    r = await pagar(mesa, "ana")
    assert r.status_code == 502 and "sin respuesta" in r.json()["detail"]
    assert (await cuenta(mesa))["reservado_centavos"] == 0
    mesa["app"].state.pey_de = original
    r = await pagar(mesa, "ana")
    assert r.status_code == 201 and r.json()["estado"] == "pendiente"
    assert (await cuenta(mesa))["reservado_centavos"] == 24000  # sin doble reserva


async def test_pey_rechaza_el_cobro(mesa):
    usar_pey(mesa, PeyQueFalla(PeyError("bad", "VALIDATION_ERROR", "req1", 400)))
    r = await pagar(mesa, "ana")
    assert r.status_code == 502 and "rechazó" in r.json()["detail"]


async def test_dos_toda_la_cuenta_a_la_vez(mesa):
    a, b = await asyncio.gather(pagar(mesa, "ana", "toda_la_cuenta"), pagar(mesa, "beto", "toda_la_cuenta"))
    assert sorted([a.status_code, b.status_code]) == [201, 409]


async def test_cancelar_sin_pago_suelta_la_reserva(mesa):
    pago = (await pagar(mesa, "ana")).json()
    r = await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/pagos/{pago['id']}/cancelar")
    assert r.json()["estado"] == "cancelado"
    assert (await cuenta(mesa))["reservado_centavos"] == 0


async def test_cancelar_algo_que_ya_se_pago_lo_confirma(mesa):
    pago = (await pagar(mesa, "ana")).json()
    idc = next(k for k, c in simulado(mesa).cobros.items() if c["metadata"]["pago_id"] == pago["id"])
    simulado(mesa).simular_pago(idc)
    r = await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/pagos/{pago['id']}/cancelar")
    assert r.json()["estado"] == "pagado"
    assert (await cuenta(mesa))["pagado_centavos"] == 24000


async def test_si_pey_no_contesta_no_se_cancela(mesa):
    pago = (await pagar(mesa, "ana")).json()
    usar_pey(mesa, PeyQueFalla(httpx.ConnectError("caído")))
    r = await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/pagos/{pago['id']}/cancelar")
    assert r.status_code == 503
    assert (await cuenta(mesa))["reservado_centavos"] == 24000


async def test_mesero_cancela_qr(mesa, mesero):  # noqa: F811
    pago = (await pagar(mesa, "beto")).json()
    r = await mesero.post(f"/api/mesero/pagos/{pago['id']}/cancelar", json={"motivo": "paga en efectivo"})
    assert r.status_code == 200 and r.json()["estado"] == "cancelado"


async def test_otro_comensal_no_cancela_mi_qr(mesa):
    pago = (await pagar(mesa, "ana")).json()
    r = await mesa["beto"].post(f"/api/sesiones/{mesa['sesion']}/pagos/{pago['id']}/cancelar")
    assert r.status_code == 404


@pytest.mark.parametrize("folio,esperado", [(1, "1"), (9_999_999, "9999999"), (10_000_000, "1"), (12_345_678, "2345679")])
def test_num_ref_siempre_de_1_a_7_digitos(folio, esperado):
    assert num_ref(folio) == esperado

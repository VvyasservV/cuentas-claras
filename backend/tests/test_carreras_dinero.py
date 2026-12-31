"""Ningún peso sin rastro: lo que pey reporta pagado termina en un pago, en saldo a favor o en la bandeja."""

import asyncio
import uuid

import httpx
import pytest

from app.servicios import pagos
from app.servicios.pey import PeyError, RespuestaDesconocida
from tests.test_barrido_aislado import PeyPorQr, fila, sql
from tests.test_cobro_codi import cuenta, mesa, pagar, simulado, usar_pey  # noqa: F401
from tests.test_cobro_mesero import mesero  # noqa: F401
from tests.test_conciliacion import conectado, idc_de, mandar, qr_pagado  # noqa: F401


class PeyALaPar:
    """Detiene las consultas hasta que lleguen todas, para que las decisiones se tomen a la vez."""

    def __init__(self, real, cuantas):
        self.real, self.barrera = real, asyncio.Barrier(cuantas)

    def __getattr__(self, nombre):
        return getattr(self.real, nombre)

    async def transaccion(self, transaction_id):
        await asyncio.wait_for(self.barrera.wait(), 5)
        return await self.real.transaccion(transaction_id)

    async def transacciones_qr(self, idc):
        await asyncio.wait_for(self.barrera.wait(), 5)
        return await self.real.transacciones_qr(idc)


async def sin_registrar(m) -> list[str]:
    """Transacciones pagadas en pey que no aparecen en ningún pago ni incidencia."""
    pagadas = {k for k, t in simulado_real(m).transacciones.items() if t["status"] == "PAID"}
    filas = await sql("SELECT pey_transaccion_id FROM pago WHERE pey_transaccion_id IS NOT NULL UNION SELECT transaccion_id FROM incidencia_cobro")
    return sorted(pagadas - set(filas.scalars()))


def simulado_real(m):
    pey = simulado(m)
    return getattr(pey, "real", pey)


async def incidencias(m):
    return (await m["dueno"].get("/api/panel/bandeja")).json()["incidencias"]


async def cancelar(m, pago, quien="ana"):
    return await m[quien].post(f"/api/sesiones/{m['sesion']}/pagos/{pago['id']}/cancelar")


async def resolver(m, pago, accion="cancelar"):
    return await m["dueno"].post(f"/api/panel/pagos/{pago['id']}/resolver", json={"accion": accion, "motivo": "lo revisé"})


# --- dos pagos del mismo QR ----------------------------------------------------------------------


async def test_dos_pagos_del_mismo_qr_a_la_vez_dejan_un_pago_y_una_incidencia(conectado):  # noqa: F811
    pago, primero = await qr_pagado(conectado)
    segundo = simulado(conectado).simular_pago(idc_de(conectado, pago["id"]))
    usar_pey(conectado, PeyALaPar(simulado(conectado), 2))
    r = await asyncio.gather(mandar(conectado, primero), mandar(conectado, segundo))
    assert sorted(x.json()["resultado"] for x in r) == ["incidencia", "pagado"]
    assert await sin_registrar(conectado) == []
    assert (await cuenta(conectado))["pagado_centavos"] == 24000
    assert [i["monto_centavos"] for i in await incidencias(conectado)] == [24000]


async def test_la_misma_transaccion_en_dos_avisos_a_la_vez_se_aplica_una_vez(conectado):  # noqa: F811
    _, evento = await qr_pagado(conectado)
    usar_pey(conectado, PeyALaPar(simulado(conectado), 2))
    r = await asyncio.gather(mandar(conectado, evento), mandar(conectado, evento))
    assert sorted(x.json()["resultado"] for x in r) == ["duplicado", "pagado"]
    assert await incidencias(conectado) == []


async def test_cancelar_y_webhook_a_la_vez_con_dos_pagos(conectado):  # noqa: F811
    pago, primero = await qr_pagado(conectado)
    simulado(conectado).simular_pago(idc_de(conectado, pago["id"]))
    usar_pey(conectado, PeyALaPar(simulado(conectado), 2))
    aviso, cancelado = await asyncio.gather(mandar(conectado, primero), cancelar(conectado, pago))
    assert aviso.status_code == 200 and cancelado.json()["estado"] == "pagado"
    assert await sin_registrar(conectado) == []
    assert len(await incidencias(conectado)) == 1


async def test_confirmar_rechaza_una_transaccion_distinta(conectado):  # noqa: F811
    pago, evento = await qr_pagado(conectado)
    await mandar(conectado, evento)
    from app import db
    from app.servicios import sesiones

    async with db.fabrica()() as s:
        igual = await pagos.confirmar(s, uuid.UUID(pago["id"]), sesiones.Actor("sistema"), pey_transaccion_id=evento["transactionId"])
        assert igual.estado == "pagado"
        with pytest.raises(pagos.ErrorPago):
            await pagos.confirmar(s, uuid.UUID(pago["id"]), sesiones.Actor("sistema"), pey_transaccion_id="OTRA")


# --- cancelar un QR que sí recibió dinero ----------------------------------------------------------


async def test_cancelar_un_qr_pagado_por_otro_monto_conserva_el_dinero(conectado):  # noqa: F811
    pago, evento = await qr_pagado(conectado)
    simulado(conectado).transacciones[evento["transactionId"]]["amount"] = 100.0
    assert (await cancelar(conectado, pago)).json()["estado"] == "en_revision"
    assert (await fila(pago["id"])).pey_transaccion_id == evento["transactionId"]
    assert (await resolver(conectado, pago)).json()["estado"] == "cancelado"
    assert (await cuenta(conectado))["saldo_a_favor"] == {conectado["ana_id"]: 10000}


async def test_cancelar_registra_todos_los_pagos_del_qr(conectado):  # noqa: F811
    pago, primero = await qr_pagado(conectado)
    simulado(conectado).transacciones[primero["transactionId"]]["amount"] = 100.0
    simulado(conectado).simular_pago(idc_de(conectado, pago["id"]))
    await cancelar(conectado, pago)
    assert await sin_registrar(conectado) == []


async def test_cancelar_con_un_monto_que_no_se_entiende_no_truena(conectado):  # noqa: F811
    pago, evento = await qr_pagado(conectado)
    simulado(conectado).transacciones[evento["transactionId"]]["amount"] = "doscientos"
    r = await cancelar(conectado, pago)
    assert r.status_code == 200 and r.json()["estado"] == "en_revision"


async def test_si_no_se_pudo_registrar_el_pago_no_se_cancela(conectado):  # noqa: F811
    pago = (await pagar(conectado, "ana")).json()
    sin_id = [{"status": "PAID", "amount": 240, "currency": "MXN"}]
    usar_pey(conectado, PeyPorQr(simulado(conectado), {idc_de(conectado, pago["id"]): sin_id}))
    assert (await cancelar(conectado, pago)).status_code == 503
    assert (await fila(pago["id"])).estado == "pendiente"


async def test_cancelar_algo_que_ya_esta_en_revision_solo_lo_informa(conectado):  # noqa: F811
    pago, evento = await qr_pagado(conectado)
    simulado(conectado).transacciones[evento["transactionId"]]["amount"] = 100.0
    await mandar(conectado, evento)
    r = await cancelar(conectado, pago)
    assert r.status_code == 200 and r.json()["estado"] == "en_revision"


# --- pagos en revisión que llegaron sin transacción ------------------------------------------------


async def en_revision_sin_transaccion(m):
    pago = (await pagar(m, "ana")).json()
    await sql("UPDATE pago SET estado = 'en_revision', motivo = 'pey reporta otro monto (100.0)' WHERE id = :id", id=uuid.UUID(pago["id"]))
    return pago


async def test_resolver_vuelve_a_preguntar_por_el_qr_antes_de_cancelar(conectado):  # noqa: F811
    pago = await en_revision_sin_transaccion(conectado)
    evento = simulado(conectado).simular_pago(idc_de(conectado, pago["id"]))
    simulado(conectado).transacciones[evento["transactionId"]]["amount"] = 100.0
    assert (await resolver(conectado, pago)).json()["estado"] == "cancelado"
    assert (await cuenta(conectado))["saldo_a_favor"] == {conectado["ana_id"]: 10000}
    assert await sin_registrar(conectado) == []


@pytest.mark.parametrize("falla", [httpx.ConnectError("caído"), PeyError("llave", "UNAUTHORIZED", "r", 401), PeyError("interno", "X", "r", 500), RespuestaDesconocida("?")])
async def test_sin_respuesta_de_pey_no_se_cancela_a_ciegas(conectado, falla):  # noqa: F811
    pago = await en_revision_sin_transaccion(conectado)
    usar_pey(conectado, PeyPorQr(simulado(conectado), {idc_de(conectado, pago["id"]): falla}))
    assert (await resolver(conectado, pago)).status_code == 503
    assert (await fila(pago["id"])).estado == "en_revision"


@pytest.mark.parametrize("respuesta", [[], PeyError("no existe", "NOT_FOUND", "r", 404)])
async def test_si_pey_no_tiene_pagos_del_qr_el_dueno_si_puede_cancelar(conectado, respuesta):  # noqa: F811
    pago = await en_revision_sin_transaccion(conectado)
    usar_pey(conectado, PeyPorQr(simulado(conectado), {idc_de(conectado, pago["id"]): respuesta}))
    assert (await resolver(conectado, pago, "confirmar")).status_code == 409
    assert (await resolver(conectado, pago)).json()["estado"] == "cancelado"
    assert (await cuenta(conectado))["saldo_a_favor"] == {}


# --- cobros del mesero -----------------------------------------------------------------------------


def cobro(m, quien="ana", **extra):
    return {"metodo": "efectivo", "opcion": "mis_platillos", "pagador_id": m[f"{quien}_id"], "operacion_id": "operacion-1", **extra}


async def test_repetir_el_mismo_cobro_no_duplica_y_lo_dice(conectado, mesero):  # noqa: F811
    url = f"/api/mesero/sesiones/{conectado['sesion']}/pagos"
    a = await mesero.post(url, json=cobro(conectado, metodo="terminal", referencia="VOU-1"))
    b = await mesero.post(url, json=cobro(conectado, metodo="terminal", referencia=" VOU-1 "))
    assert (a.status_code, a.json()["nuevo"], b.status_code, b.json()["nuevo"]) == (201, True, 200, False)
    assert a.json()["pago"]["id"] == b.json()["pago"]["id"]


@pytest.mark.parametrize("cambio", [
    {"quien": "beto"}, {"opcion": "toda_la_cuenta"}, {"propina_porcentaje": 10}, {"metodo": "terminal", "referencia": "VOU-1"},
])
async def test_el_mismo_id_con_otro_cobro_es_422(conectado, mesero, cambio):  # noqa: F811
    url = f"/api/mesero/sesiones/{conectado['sesion']}/pagos"
    assert (await mesero.post(url, json=cobro(conectado))).status_code == 201
    r = await mesero.post(url, json=cobro(conectado, **cambio))
    assert r.status_code == 422 and "otro cobro" in r.json()["detail"]
    assert (await cuenta(conectado))["pagado_centavos"] == 24000


async def test_otro_folio_de_terminal_con_el_mismo_id_es_422(conectado, mesero):  # noqa: F811
    url = f"/api/mesero/sesiones/{conectado['sesion']}/pagos"
    await mesero.post(url, json=cobro(conectado, metodo="terminal", referencia="VOU-1"))
    assert (await mesero.post(url, json=cobro(conectado, metodo="terminal", referencia="VOU-2"))).status_code == 422


async def test_un_cobro_anterior_sin_huella_se_compara_por_sus_datos(conectado, mesero):  # noqa: F811
    url = f"/api/mesero/sesiones/{conectado['sesion']}/pagos"
    a = await mesero.post(url, json=cobro(conectado))
    await sql("ALTER TABLE pago DISABLE TRIGGER USER")
    await sql("UPDATE pago SET idempotency_hash = NULL")
    await sql("ALTER TABLE pago ENABLE TRIGGER USER")
    b = await mesero.post(url, json=cobro(conectado))
    assert b.status_code == 200 and b.json()["pago"]["id"] == a.json()["pago"]["id"]
    assert (await mesero.post(url, json=cobro(conectado, "beto"))).status_code == 422


async def test_una_propina_fuera_de_rango_es_422(conectado, mesero):  # noqa: F811
    url = f"/api/mesero/sesiones/{conectado['sesion']}/pagos"
    assert (await mesero.post(url, json=cobro(conectado, propina_monto=3_000_000_000))).status_code == 422
    assert (await pagar(conectado, "ana", propina_monto=3_000_000_000)).status_code == 422
    assert (await pagar(conectado, "ana", "otra_cantidad", monto=3_000_000_000)).status_code == 422

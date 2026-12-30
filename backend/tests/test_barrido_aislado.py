"""El barrido atiende cada cobro por separado: uno defectuoso no detiene a los demás."""

import asyncio
import uuid

import httpx
import pytest
from sqlalchemy import text

from app import db
from app.servicios import conciliacion
from app.servicios.cobros import LlaveInvalida
from app.servicios.pey import PeyError
from tests.test_cobro_codi import cuenta, mesa, pagar, simulado, usar_pey  # noqa: F401
from tests.test_conciliacion import barrer, conectado, idc_de, mandar  # noqa: F401

NO_EXISTE = PeyError("no existe", "NOT_FOUND", "req-1", 404)
LLAVE_MALA = PeyError("llave", "UNAUTHORIZED", "req-2", 401)
CAIDO = PeyError("interno", "INTERNAL_SERVER_ERROR", "req-3", 500)


class PeyPorQr:
    """pey simulado que responde algo distinto para ciertos QR."""

    def __init__(self, real, respuestas):
        self.real, self.respuestas, self.consultas = real, respuestas, []

    def __getattr__(self, nombre):
        return getattr(self.real, nombre)

    async def transacciones_qr(self, idc):
        self.consultas.append(idc)
        await asyncio.sleep(0.02)
        r = self.respuestas.get(idc)
        if isinstance(r, Exception):
            raise r
        return r if r is not None else await self.real.transacciones_qr(idc)


async def sql(consulta, **valores):
    async with db.fabrica()() as s:
        r = await s.execute(text(consulta), valores)
        await s.commit()
        return r


async def vencer(minutos=1):
    await sql("UPDATE pago SET expira_en = now() - make_interval(mins => :m) WHERE estado = 'pendiente'", m=minutos)


async def ya_toca():
    await sql("UPDATE pago SET proximo_intento_en = NULL")


async def fila(pago_id):
    r = await sql("SELECT estado, motivo, consultas_rechazadas, extract(epoch FROM proximo_intento_en - now()) AS espera, "
                  "pey_transaccion_id FROM pago WHERE id = :id", id=uuid.UUID(pago_id))
    return r.one()


async def dos_cobros(m, respuesta_ana):
    """El de Ana recibe `respuesta_ana`; el de Beto sí se pagó."""
    ana, beto = (await pagar(m, "ana")).json(), (await pagar(m, "beto")).json()
    sim = simulado(m)
    sim.simular_pago(idc_de(m, beto["id"]))
    pey = PeyPorQr(sim, {idc_de(m, ana["id"]): respuesta_ana})
    usar_pey(m, pey)
    await vencer()
    return ana, beto, pey


@pytest.mark.parametrize("basura", [
    [],
    [{"status": "PAID", "amount": 240}],  # sin id
    ["no es una transacción"],
    RuntimeError("algo que nadie previó"),
    NO_EXISTE,
    httpx.ReadTimeout("lento"),
], ids=["sin_pagos", "sin_id", "otro_tipo", "error_inesperado", "404", "timeout"])
async def test_un_cobro_defectuoso_no_detiene_a_los_demas(conectado, basura):  # noqa: F811
    ana, beto, _ = await dos_cobros(conectado, basura)
    assert (await barrer(conectado))["pagados"] == 1
    assert (await fila(beto["id"])).estado == "pagado"
    assert (await fila(ana["id"])).estado in ("pendiente", "expirado")


async def test_monto_que_no_se_entiende_queda_en_revision(conectado):  # noqa: F811
    ana, beto, _ = await dos_cobros(conectado, [{"id": "TX-RARA", "status": "PAID", "amount": "abc", "currency": "MXN"}])
    r = await barrer(conectado)
    assert (r["pagados"], r["en_revision"]) == (1, 1)
    f = await fila(ana["id"])
    assert (f.estado, f.pey_transaccion_id) == ("en_revision", "TX-RARA")


async def test_qr_que_pey_no_reconoce_llega_a_la_bandeja_y_libera_a_quien_paga(conectado):  # noqa: F811
    ana, _, pey = await dos_cobros(conectado, NO_EXISTE)
    for n in range(1, conciliacion.MAX_RECHAZOS):
        await barrer(conectado)
        f = await fila(ana["id"])
        assert (f.estado, f.consultas_rechazadas) == ("pendiente", n)
        assert (await pagar(conectado, "ana")).status_code == 409  # todavía puede aparecer su pago
        await ya_toca()
    assert (await barrer(conectado))["en_revision"] == 1
    bandeja = (await conectado["dueno"].get("/api/panel/bandeja")).json()
    assert [p["id"] for p in bandeja["pagos_en_revision"]] == [ana["id"]]
    assert "404" in bandeja["pagos_en_revision"][0]["motivo"]
    assert (await pagar(conectado, "ana")).status_code == 201


async def test_pey_caido_no_cuenta_como_rechazo_y_espera_cada_vez_mas(conectado):  # noqa: F811
    ana, _, _ = await dos_cobros(conectado, CAIDO)
    for _ in range(conciliacion.MAX_RECHAZOS + 1):
        await barrer(conectado)
        await ya_toca()
    await barrer(conectado)
    f = await fila(ana["id"])
    assert (f.estado, f.consultas_rechazadas) == ("pendiente", 0) and 50 < f.espera <= 61
    await ya_toca()
    await vencer(minutos=20)
    await barrer(conectado)
    assert 290 < (await fila(ana["id"])).espera <= 301
    await ya_toca()
    await vencer(minutos=300)
    await barrer(conectado)
    assert 590 < (await fila(ana["id"])).espera <= 601


async def test_un_dia_sin_respuesta_lo_pone_a_la_vista_del_dueno(conectado):  # noqa: F811
    ana, _, _ = await dos_cobros(conectado, CAIDO)
    await vencer(minutos=24 * 60 + 1)
    assert (await barrer(conectado))["en_revision"] == 1
    assert (await fila(ana["id"])).estado == "en_revision"


async def test_no_se_consulta_antes_de_que_le_toque(conectado):  # noqa: F811
    _, _, pey = await dos_cobros(conectado, CAIDO)
    await barrer(conectado)
    antes = len(pey.consultas)
    await barrer(conectado)
    assert len(pey.consultas) == antes


async def test_dos_barridos_a_la_vez_se_reparten_los_cobros(conectado):  # noqa: F811
    _, _, pey = await dos_cobros(conectado, None)
    a, b = await asyncio.gather(barrer(conectado), barrer(conectado))
    assert len(pey.consultas) == len(set(pey.consultas)) == 2
    assert a["pagados"] + b["pagados"] == 1 and a["expirados"] + b["expirados"] == 1


async def test_pago_que_aparece_estando_en_revision_se_puede_confirmar(conectado):  # noqa: F811
    ana = (await pagar(conectado, "ana")).json()
    sim, idc = simulado(conectado), idc_de(conectado, ana["id"])
    usar_pey(conectado, PeyPorQr(sim, {idc: NO_EXISTE}))
    await vencer()
    await sql("UPDATE pago SET consultas_rechazadas = :n", n=conciliacion.MAX_RECHAZOS - 1)
    assert (await barrer(conectado))["en_revision"] == 1
    resolver = f"/api/panel/pagos/{ana['id']}/resolver"
    r = await conectado["dueno"].post(resolver, json={"accion": "confirmar", "motivo": "dice que pagó"})
    assert r.status_code == 409 and "todavía no reporta" in r.json()["detail"]
    evento = sim.simular_pago(idc)
    assert (await mandar(conectado, evento)).json()["resultado"] == "en_revision"
    bandeja = (await conectado["dueno"].get("/api/panel/bandeja")).json()
    assert bandeja["incidencias"] == []  # un solo pendiente por el mismo dinero
    assert bandeja["pagos_en_revision"][0]["transaccion_id"] == evento["transactionId"]
    r = await conectado["dueno"].post(resolver, json={"accion": "confirmar", "motivo": "ya apareció"})
    assert r.status_code == 200 and r.json()["estado"] == "pagado"
    assert (await cuenta(conectado))["pagado_centavos"] == 24000


@pytest.mark.parametrize("como", ["pey_responde_401", "no_se_puede_descifrar"])
async def test_llave_rechazada_avisa_al_dueno_y_se_recupera_al_cambiarla(conectado, como):  # noqa: F811
    ana, _, pey = await dos_cobros(conectado, LLAVE_MALA)
    dueno, bueno = conectado["dueno"], simulado(conectado).real
    if como == "no_se_puede_descifrar":
        def pey_de(_r):
            raise LlaveInvalida("no se pudo descifrar")
        conectado["app"].state.pey_de = pey_de
    else:
        pey.respuestas = dict.fromkeys(bueno.cobros, LLAVE_MALA)
    assert (await dueno.get("/api/panel/pey")).json()["llave_rechazada"] is False
    for _ in range(conciliacion.MAX_RECHAZOS + 1):
        await barrer(conectado)
        await ya_toca()
    await barrer(conectado)
    assert (await dueno.get("/api/panel/pey")).json()["llave_rechazada"] is True
    assert (await fila(ana["id"])).estado == "pendiente"  # el problema es la llave, no el cobro

    r = await dueno.put("/api/panel/pey", json={"api_key": "sk_live_llave_nueva"})
    assert r.json()["llave_rechazada"] is False
    conectado["app"].state.pey_de = lambda _r: bueno
    assert (await barrer(conectado))["pagados"] == 1  # sin esperar el siguiente turno


async def test_llave_rechazada_al_crear_el_qr_tambien_avisa(conectado):  # noqa: F811
    sim = simulado(conectado)

    class Rechaza(PeyPorQr):
        async def crear_qr(self, *a, **k):
            raise LLAVE_MALA

    usar_pey(conectado, Rechaza(sim, {}))
    assert (await pagar(conectado, "ana")).status_code == 502
    assert (await conectado["dueno"].get("/api/panel/pey")).json()["llave_rechazada"] is True
    conectado["app"].state.pey_de = lambda _r: sim
    assert (await pagar(conectado, "ana")).status_code == 201
    assert (await conectado["dueno"].get("/api/panel/pey")).json()["llave_rechazada"] is False


def test_llave_cifrada_con_otra_clave_se_reporta_como_invalida(cfg):
    from dataclasses import replace

    from cryptography.fernet import Fernet

    from app.cifrado import Cifrador
    from app.modelos import Restaurante
    from app.servicios.cobros import fabrica_pey

    r = Restaurante(nombre="X", slug="x", pey_api_key_cifrada=Cifrador(Fernet.generate_key().decode()).cifrar("sk_live_x"))
    with pytest.raises(LlaveInvalida):
        fabrica_pey(replace(cfg, pey_modo="live"))(r)


async def test_una_transaccion_olvidada_no_dura_para_siempre(app):
    async with db.fabrica()() as s:
        assert (await s.execute(text("SHOW idle_in_transaction_session_timeout"))).scalar_one() == "1min"

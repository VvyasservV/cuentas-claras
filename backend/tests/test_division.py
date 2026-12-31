"""Dividir entre todos: la mesa acuerda entre cuántos y el servidor calcula la parte de cada quien."""

import asyncio
import random
import uuid

import pytest
from sqlalchemy import text

from app import db
from tests.conftest import cliente
from tests.test_barrido_aislado import sql
from tests.test_cobro_codi import cuenta, mesa, pagar  # noqa: F401
from tests.test_cobro_mesero import mesero  # noqa: F401


async def snap(m):
    return (await m["ana"].get(f"/api/sesiones/{m['sesion']}")).json()


async def acordar(m, personas, quien="ana"):
    return await m[quien].post(f"/api/sesiones/{m['sesion']}/division", json={"personas": personas})


async def precio(total):
    """Deja un solo platillo con ese importe, para revisar centavos."""
    await sql("UPDATE item SET cancelado = true WHERE nombre_snapshot = 'tacos'")
    await sql("UPDATE item SET precio_unitario_centavos = :t WHERE nombre_snapshot = 'pizza'", t=total)
    await sql("UPDATE porcion SET monto_centavos = CASE WHEN i.nombre_snapshot = 'pizza' THEN :t ELSE 0 END FROM item i WHERE i.id = porcion.item_id", t=total)


async def efectivo(mesero, m, quien="ana", personas=None):  # noqa: F811
    r = await mesero.post(f"/api/mesero/sesiones/{m['sesion']}/pagos", json={
        "metodo": "efectivo", "opcion": "dividir", "pagador_id": m[f"{quien}_id"], "personas": personas, "operacion_id": str(uuid.uuid4()),
    })
    assert r.status_code == 201, r.text
    return r.json()["pago"]["monto_consumo_centavos"]


@pytest.mark.parametrize("pantallas", [(4, 4, 4, 4), (4, 3, 2, 1), (4, 2, 7, None), (4, None, None, None)])
async def test_cuatro_pagos_de_una_cuenta_de_500_son_iguales(mesa, mesero, pantallas):  # noqa: F811
    await precio(50000)
    pagos = [await efectivo(mesero, mesa, azar, p) for azar, p in zip(("ana", "beto", "beto", "ana"), pantallas)]
    assert pagos == [12500] * 4
    assert (await cuenta(mesa))["saldo_centavos"] == 0


@pytest.mark.parametrize("personas", range(2, 13))
async def test_las_partes_difieren_a_lo_mas_un_centavo(mesa, mesero, personas):  # noqa: F811
    total = random.Random(personas).randint(10_000, 99_999)
    await precio(total)
    assert (await acordar(mesa, personas)).status_code == 200
    pagos = [await efectivo(mesero, mesa) for _ in range(personas)]
    assert sum(pagos) == total and max(pagos) - min(pagos) <= 1


async def test_el_acuerdo_lo_ven_todos(mesa):  # noqa: F811
    await precio(50000)
    assert (await snap(mesa))["division"] is None
    assert (await acordar(mesa, 4)).json()["division"] == {
        "personas": 4, "tomadas": 0, "restantes": 4, "cuota_centavos": 12500, "acordada_por": mesa["ana_id"],
    }
    visto = (await mesa["beto"].get(f"/api/sesiones/{mesa['sesion']}")).json()["division"]
    assert visto["cuota_centavos"] == 12500 and visto["personas"] == 4


async def test_cotizar_y_pagar_dan_la_misma_parte_sin_mandar_personas(mesa):  # noqa: F811
    await precio(50000)
    await acordar(mesa, 4)
    r = await mesa["beto"].post(f"/api/sesiones/{mesa['sesion']}/pagos/cotizar", json={"opcion": "dividir"})
    assert r.json()["monto_consumo_centavos"] == 12500
    assert (await pagar(mesa, "beto", "dividir")).json()["monto_consumo_centavos"] == 12500
    d = (await snap(mesa))["division"]
    assert (d["tomadas"], d["restantes"], d["cuota_centavos"]) == (1, 3, 12500)


async def test_sin_acuerdo_ni_personas_es_422(mesa):  # noqa: F811
    assert (await pagar(mesa, "ana", "dividir")).status_code == 422


async def test_dos_partes_a_la_vez_salen_iguales(mesa):  # noqa: F811
    await precio(50000)
    a, b = await asyncio.gather(pagar(mesa, "ana", "dividir", personas=4), pagar(mesa, "beto", "dividir", personas=4))
    assert [a.json()["monto_consumo_centavos"], b.json()["monto_consumo_centavos"]] == [12500, 12500]
    assert (await sql("SELECT count(*) FROM division")).scalar_one() == 1


async def test_un_cobro_cancelado_devuelve_su_parte(mesa, mesero):  # noqa: F811
    await precio(50000)
    pago = (await pagar(mesa, "ana", "dividir", personas=4)).json()
    await mesa["ana"].post(f"/api/sesiones/{mesa['sesion']}/pagos/{pago['id']}/cancelar")
    assert (await snap(mesa))["division"]["tomadas"] == 0
    assert [await efectivo(mesero, mesa) for _ in range(4)] == [12500] * 4


async def test_lo_que_se_pide_despues_se_reparte_entre_los_que_faltan(mesa, mesero, menu):  # noqa: F811
    await precio(50000)
    await acordar(mesa, 4)
    assert await efectivo(mesero, mesa) == 12500
    url = f"/api/sesiones/{mesa['sesion']}"
    await mesa["beto"].post(f"{url}/items", json={"platillo_id": menu["guacamole"]})  # $90 más
    await mesa["beto"].post(f"{url}/rondas")
    assert (await snap(mesa))["division"]["cuota_centavos"] == 15500
    assert [await efectivo(mesero, mesa) for _ in range(3)] == [15500] * 3
    assert (await cuenta(mesa))["saldo_centavos"] == 0


async def test_cambiar_el_acuerdo_solo_mueve_lo_que_falta(mesa, mesero):  # noqa: F811
    await precio(50000)
    await acordar(mesa, 4)
    await efectivo(mesero, mesa)
    r = await acordar(mesa, 6, "beto")
    assert r.json()["division"] == {"personas": 6, "tomadas": 1, "restantes": 5, "cuota_centavos": 7500, "acordada_por": mesa["beto_id"]}
    assert (await acordar(mesa, 1)).status_code == 409  # ya pagó una persona y todavía se debe
    assert [await efectivo(mesero, mesa) for _ in range(5)] == [7500] * 5


async def test_al_terminar_un_acuerdo_se_puede_empezar_otro(mesa, mesero, menu):  # noqa: F811
    await precio(50000)
    await acordar(mesa, 2)
    assert [await efectivo(mesero, mesa) for _ in range(2)] == [25000] * 2
    url = f"/api/sesiones/{mesa['sesion']}"
    await mesa["ana"].post(f"{url}/items", json={"platillo_id": menu["guacamole"]})
    await mesa["ana"].post(f"{url}/rondas")
    assert (await snap(mesa))["division"] is None
    assert [await efectivo(mesero, mesa, personas=3) for _ in range(3)] == [3000] * 3


async def test_el_mesero_tambien_acuerda_y_los_extranos_no(app, datos, mesa, mesero):  # noqa: F811
    from tests.test_pedidos import unir

    r = await mesero.post(f"/api/mesero/sesiones/{mesa['sesion']}/division", json={"personas": 3})
    assert r.json()["division"]["personas"] == 3 and r.json()["division"]["acordada_por"] is None
    async with cliente(app) as otro:
        await unir(otro, datos, "Otro", i=1)
        assert (await otro.post(f"/api/sesiones/{mesa['sesion']}/division", json={"personas": 3})).status_code == 403
    assert (await acordar(mesa, 0)).status_code == 422 and (await acordar(mesa, 51)).status_code == 422


async def test_un_restaurante_puede_volver_a_la_division_anterior(mesa, mesero, dueno):  # noqa: F811
    assert (await dueno.patch("/api/panel/ajustes", json={"dividir_por_acuerdo": False})).status_code == 200
    await precio(50000)
    assert (await acordar(mesa, 4)).status_code == 409
    assert await efectivo(mesero, mesa, personas=4) == 12500
    assert (await snap(mesa))["division"] is None
    async with db.fabrica()() as s:
        assert (await s.execute(text("SELECT count(*) FROM division"))).scalar_one() == 0

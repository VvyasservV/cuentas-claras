import asyncio
import uuid

from sqlalchemy import select

from app import db
from app.modelos import Auditoria, Evento
from app.servicios import sesiones, tiempo_real
from tests.conftest import cliente, configurar


def qr(datos, i=0):
    return datos["mesas"][i].qr_token


async def test_ver_mesa_sin_sesion(app, datos):
    async with cliente(app) as c:
        r = await c.get(f"/api/mesas/{qr(datos)}")
    assert r.status_code == 200
    assert r.json()["sesion_activa"] is False
    assert r.json()["puede_abrir"] is True


async def test_qr_inexistente(app, datos):
    async with cliente(app) as c:
        assert (await c.get("/api/mesas/nope")).status_code == 404


async def test_primer_cliente_abre_y_el_segundo_se_une(app, datos):
    async with cliente(app) as ana, cliente(app) as beto:
        r1 = await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})
        r2 = await beto.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "  Beto  "})
        assert r1.status_code == r2.status_code == 200
        assert r1.json()["id"] == r2.json()["id"]
        assert [c["alias"] for c in r2.json()["comensales"]] == ["Ana", "Beto"]
        assert r2.json()["estado"] == "abierta"
        assert "codigo_corto" not in r2.json()  # el código no se le muestra al comensal

        sesion_id = r1.json()["id"]
        r = await ana.get(f"/api/sesiones/{sesion_id}")
        assert r.status_code == 200 and r.json()["version"] == 2
        assert r.json()["yo"] == r1.json()["yo"]


async def test_dos_escaneos_al_mismo_tiempo_abren_una_sola_sesion(app, datos):
    clientes = [cliente(app) for _ in range(5)]
    try:
        respuestas = await asyncio.gather(
            *(c.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": f"C{i}"}) for i, c in enumerate(clientes))
        )
    finally:
        for c in clientes:
            await c.aclose()
    assert {r.status_code for r in respuestas} == {200}
    assert len({r.json()["id"] for r in respuestas}) == 1


async def test_sin_cookie_no_ve_la_sesion(app, datos):
    async with cliente(app) as ana, cliente(app) as extrano:
        sesion_id = (await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})).json()["id"]
        assert (await extrano.get(f"/api/sesiones/{sesion_id}")).status_code == 403


async def test_alias_vacio(app, datos):
    async with cliente(app) as c:
        assert (await c.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "   "})).status_code == 422


async def test_apertura_solo_mesero(app, datos, mesero):
    await configurar(apertura_sesion="mesero")
    async with cliente(app) as ana:
        r = await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})
        assert r.status_code == 409
        await mesero.post(f"/api/mesero/mesas/{datos['mesas'][0].id}/abrir")
        r = await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})
        assert r.status_code == 200 and r.json()["estado"] == "abierta"


async def test_cliente_abre_y_mesero_autoriza(app, datos, mesero):
    await configurar(apertura_sesion="cliente_autorizado")
    async with cliente(app) as ana:
        r = await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})
        assert r.json()["estado"] == "por_autorizar"
    r = await mesero.post(f"/api/mesero/mesas/{datos['mesas'][0].id}/abrir")
    assert r.status_code == 200 and r.json()["estado"] == "abierta"
    async with db.fabrica()() as s:
        acciones = list(await s.scalars(select(Auditoria.accion).order_by(Auditoria.id)))
    assert acciones == ["abrir_mesa", "autorizar_mesa"]


async def test_codigo_corto(app, datos, mesero):
    await configurar(pide_codigo_sesion=True)
    async with cliente(app) as ana, cliente(app) as beto:
        await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})
        mesas = (await mesero.get("/api/mesero/mesas")).json()
        codigo = mesas[0]["sesion"]["codigo_corto"]
        assert (await beto.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Beto", "codigo": "xxxx"})).status_code == 403
        assert (await beto.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Beto", "codigo": codigo})).status_code == 200


async def test_mesero_opera_mesa_sin_celulares(app, datos, mesero):
    mesa1, mesa2 = datos["mesas"]
    sesion = (await mesero.post(f"/api/mesero/mesas/{mesa1.id}/abrir")).json()
    assert (await mesero.post(f"/api/mesero/mesas/{mesa1.id}/abrir")).status_code == 409

    r = await mesero.post(f"/api/mesero/sesiones/{sesion['id']}/comensales", json={"alias": "Señor de lentes"})
    assert r.status_code == 201 and r.json()["sin_telefono"] is True

    r = await mesero.post(f"/api/mesero/sesiones/{sesion['id']}/mover", json={"mesa_id": str(mesa2.id)})
    assert r.status_code == 200 and r.json()["mesa"]["numero"] == "2"

    mesas = {m["numero"]: m["estado"] for m in (await mesero.get("/api/mesero/mesas")).json()}
    assert mesas == {"1": "libre", "2": "abierta"}

    r = await mesero.post(f"/api/mesero/sesiones/{sesion['id']}/cerrar", json={})
    assert r.status_code == 200 and r.json()["estado"] == "cerrada"
    assert (await mesero.post(f"/api/mesero/sesiones/{sesion['id']}/cerrar", json={})).status_code == 409


async def test_no_mueve_a_mesa_ocupada(app, datos, mesero):
    mesa1, mesa2 = datos["mesas"]
    s1 = (await mesero.post(f"/api/mesero/mesas/{mesa1.id}/abrir")).json()
    await mesero.post(f"/api/mesero/mesas/{mesa2.id}/abrir")
    r = await mesero.post(f"/api/mesero/sesiones/{s1['id']}/mover", json={"mesa_id": str(mesa2.id)})
    assert r.status_code == 409


async def test_pedir_cuenta(app, datos):
    async with cliente(app) as ana:
        s = (await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})).json()
        r = await ana.post(f"/api/sesiones/{s['id']}/pedir-cuenta")
        assert r.json()["estado"] == "cuenta_pedida"
        assert (await ana.post(f"/api/sesiones/{s['id']}/pedir-cuenta")).status_code == 409


async def test_permisos_staff(app, datos):
    async with cliente(app) as anonimo, cliente(app) as cocina:
        assert (await anonimo.get("/api/mesero/mesas")).status_code == 401
        await cocina.post("/api/auth/login", json={"email": "cocina@prueba.local", "password": "clave-cocina"})
        assert (await cocina.get("/api/mesero/mesas")).status_code == 403
        r = await anonimo.post("/api/auth/login", json={"email": "mesero@prueba.local", "password": "mala"})
        assert r.status_code == 401


async def test_cada_cambio_deja_evento_con_version(app, datos):
    async with cliente(app) as ana, cliente(app) as beto:
        s = (await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})).json()
        await beto.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Beto"})
    async with db.fabrica()() as sdb:
        eventos = await tiempo_real.eventos_desde(sdb, [tiempo_real.canal_sesion(s["id"])], 0)
        piso = list(await sdb.scalars(select(Evento.tipo).where(Evento.canal.like("piso:%")).order_by(Evento.id)))
    assert [e.sesion_version for e in eventos] == [1, 2]
    assert [e.payload for e in eventos] == [{"version": 1}, {"version": 2}]
    assert piso == ["sesion.abierta", "sesion.actualizada"]


async def test_stream_reenvia_desde_last_event_id(app, datos):
    async with cliente(app) as ana, cliente(app) as beto:
        s = (await ana.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Ana"})).json()
        await beto.post(f"/api/mesas/{qr(datos)}/unirse", json={"alias": "Beto"})
    canal = [tiempo_real.canal_sesion(s["id"])]
    async with db.fabrica()() as sdb:
        primero = (await tiempo_real.eventos_desde(sdb, canal, 0))[0].id
    gen = sesiones.stream_de_mesa(db.fabrica(), uuid.UUID(s["id"]), datos["restaurante"].id, primero)
    assert "event: listo" in await asyncio.wait_for(gen.__anext__(), timeout=2)
    trozo = await asyncio.wait_for(gen.__anext__(), timeout=2)
    await gen.aclose()
    assert trozo.startswith(f"id: {primero + 2}\nevent: sesion.snapshot")  # en medio va el del piso
    assert '"Beto"' in trozo


async def test_salud(app):
    async with cliente(app) as c:
        assert (await c.get("/api/salud")).json() == {"ok": True}

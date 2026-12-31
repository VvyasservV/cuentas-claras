"""Ningún evento se pierde, llegan al momento y no cuestan nada mientras no pasa nada."""

import asyncio
import json
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import Text, cast, event, func, select
from sqlalchemy.orm import Session
from sqlalchemy.util import await_only

from app import db, seguridad
from app.modelos import Evento, Restaurante, SesionMesa
from app.servicios import personal, sesiones, tiempo_real
from tests.conftest import cliente
from tests.test_barrido_aislado import sql
from tests.test_pedidos import unir


async def leer(gen, cuantos, espera=3.0):
    """Los siguientes eventos con datos, sin contar el saludo ni los pings."""
    vistos = []
    async with asyncio.timeout(espera):
        async for trozo in gen:
            if "event: listo" not in trozo and "event: ping" not in trozo:
                vistos.append(trozo)
            if len(vistos) == cuantos:
                break
    return vistos


@pytest.fixture
def pausa_al_confirmar():
    """La sesión marcada como lenta se detiene con el evento ya insertado y sin confirmar."""
    insertado = asyncio.Event()

    def pausar(session):
        if session.info.pop("lenta", False):
            session.flush()
            insertado.set()
            await_only(asyncio.sleep(0.6))

    event.listen(Session, "before_commit", pausar)
    yield insertado
    event.remove(Session, "before_commit", pausar)


async def publicar(restaurante_id, canal, n, lenta=False):
    async with db.fabrica()() as s:
        tiempo_real.publicar(s, restaurante_id, canal, "ronda.nueva", {"n": n})
        s.info["lenta"] = lenta
        await s.commit()


async def test_el_que_confirma_tarde_no_se_pierde(app, datos, pausa_al_confirmar, monkeypatch):
    monkeypatch.setattr(tiempo_real, "INTERVALO_S", 0.05)  # que consulte durante la pausa
    r = datos["restaurante"].id
    gen = tiempo_real.stream(db.fabrica(), ["cocina:x"], 0)
    lectura = asyncio.create_task(leer(gen, 2))
    primera = asyncio.create_task(publicar(r, "cocina:x", 1, lenta=True))
    await asyncio.wait_for(pausa_al_confirmar.wait(), 2)
    await publicar(r, "cocina:x", 2)
    await primera
    recibidos = [json.loads(t.split("data: ")[1])["n"] for t in await lectura]
    await gen.aclose()
    assert recibidos == [1, 2]


async def test_editar_el_restaurante_no_se_traba_con_un_pedido(app, datos, pausa_al_confirmar):
    """El panel bloquea la fila del restaurante y luego publica; un pedido publica al mismo tiempo."""
    r = datos["restaurante"].id
    lenta = asyncio.create_task(publicar(r, "cocina:x", 1, lenta=True))
    await asyncio.wait_for(pausa_al_confirmar.wait(), 2)

    async def panel():
        async with db.fabrica()() as s:
            await s.scalar(select(Restaurante).where(Restaurante.id == r).with_for_update())
            tiempo_real.publicar(s, r, "menu:x", "menu.marca", {})
            await s.commit()

    async with asyncio.timeout(3):
        await asyncio.gather(lenta, panel(), *(publicar(r, "cocina:x", n) for n in range(5)))


async def test_lo_que_se_deshace_no_se_avisa(app, datos):
    r = datos["restaurante"].id
    async with db.fabrica()() as s:
        tiempo_real.publicar(s, r, "cocina:x", "ronda.nueva", {})
        await s.rollback()
        await s.commit()
        assert await s.scalar(select(func.count()).select_from(Evento)) == 0


async def test_solo_se_publican_tipos_que_la_interfaz_conoce(app, datos):
    fuente = (Path(__file__).parents[2] / "frontend/src/eventos.ts").read_text()
    lista = re.search(r"TIPOS_EVENTO = \[(.*?)\]", fuente, re.S).group(1)
    assert set(re.findall(r'"([^"]+)"', lista)) == set(tiempo_real.TIPOS)
    async with db.fabrica()() as s:
        with pytest.raises(ValueError):
            tiempo_real.publicar(s, datos["restaurante"].id, "cocina:x", "ronda.inventada", {})


# --- avisos inmediatos -----------------------------------------------------------------------------


@pytest.fixture
async def avisos(app):
    tarea = asyncio.create_task(tiempo_real.escuchar_avisos(db.conexion_avisos))
    async with asyncio.timeout(5):
        while not tiempo_real.timbre.conectado:
            await asyncio.sleep(0.02)
    yield
    tarea.cancel()
    await asyncio.gather(tarea, return_exceptions=True)


async def test_cien_pantallas_en_reposo_no_consultan_y_el_aviso_llega_al_momento(app, datos, avisos):
    r = datos["restaurante"].id
    gens = [tiempo_real.stream(db.fabrica(), [f"cocina:{i % 2}"], None) for i in range(100)]
    lecturas = [asyncio.create_task(leer(g, 1, 10)) for g in gens]
    await asyncio.sleep(1.5)  # se conectan todas
    consultas = []
    motor = db.motor().sync_engine
    event.listen(motor, "before_cursor_execute", lambda *a: consultas.append(a[2]))
    await asyncio.sleep(2)
    assert consultas == []
    inicio = asyncio.get_running_loop().time()
    await publicar(r, "cocina:1", 7)
    await asyncio.gather(*lecturas[1::2])
    assert asyncio.get_running_loop().time() - inicio < 0.5
    assert not any(t.done() for t in lecturas[0::2])  # las de otro canal ni se enteran
    for t in lecturas[0::2]:
        t.cancel()
    await asyncio.gather(*lecturas, return_exceptions=True)
    for g in gens:
        await g.aclose()
    assert not tiempo_real.timbre.suscritos


@pytest.mark.parametrize("como", ["desactivar", "salir"])
async def test_quitar_el_acceso_corta_la_pantalla_al_momento(app, datos, dueno, mesero, avisos, como):
    persona = next(p for p in (await dueno.get("/api/panel/personal")).json() if p["rol"] == "mesero")
    sesion = seguridad.leer_staff(mesero.cookies[seguridad.COOKIE_STAFF], "x" * 40)
    gen = tiempo_real.stream(db.fabrica(), personal.canales(uuid.UUID(persona["id"]), "piso:x"), None, vigente=personal.sigue_vigente(sesion))
    vistos = []

    async def oir():
        async for t in gen:
            vistos.append(t)

    tarea = asyncio.create_task(oir())
    await asyncio.sleep(0.3)
    if como == "desactivar":
        assert (await dueno.patch(f"/api/panel/personal/{persona['id']}", json={"activo": False})).status_code == 200
    else:
        assert (await mesero.post("/api/auth/logout")).status_code == 204
    await asyncio.wait_for(tarea, 1)
    assert "event: fin" in vistos[-1]


async def test_si_se_cae_la_conexion_de_avisos_se_recupera(app, datos, avisos):
    r = datos["restaurante"].id
    gen = tiempo_real.stream(db.fabrica(), ["cocina:x"], None)
    lectura = asyncio.create_task(leer(gen, 2, 6))
    await asyncio.sleep(0.3)
    await sql("SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = current_database() AND query ILIKE 'listen%'")
    await publicar(r, "cocina:x", 1)
    async with asyncio.timeout(5):
        while not tiempo_real.timbre.conectado:
            await asyncio.sleep(0.02)
    await publicar(r, "cocina:x", 2)
    assert len(await lectura) == 2
    await gen.aclose()


async def test_sin_avisos_sigue_funcionando_por_sondeo(app, datos):
    assert not tiempo_real.timbre.conectado
    gen = tiempo_real.stream(db.fabrica(), ["cocina:x"], None)
    lectura = asyncio.create_task(leer(gen, 1))
    await asyncio.sleep(0.3)
    await publicar(datos["restaurante"].id, "cocina:x", 1)
    assert len(await lectura) == 1
    await gen.aclose()


# --- la mesa ---------------------------------------------------------------------------------------


async def test_el_evento_no_crece_con_la_cuenta(app, datos, menu):
    async with cliente(app) as ana:
        s = (await unir(ana, datos, "Ana"))["id"]
        for _ in range(12):
            await ana.post(f"/api/sesiones/{s}/items", json={"platillo_id": menu["pizza"]})
    async with db.fabrica()() as sdb:
        tamanos = list(await sdb.scalars(select(func.length(cast(Evento.payload, Text))).order_by(Evento.id)))
        assert max(tamanos) < 300
        assert "Ana" not in str(list(await sdb.scalars(select(Evento.payload))))


async def test_varios_cambios_juntos_llegan_como_un_solo_estado(app, datos, menu):
    async with cliente(app) as ana:
        s = (await unir(ana, datos, "Ana"))["id"]
        for _ in range(3):
            await ana.post(f"/api/sesiones/{s}/items", json={"platillo_id": menu["pizza"]})
    async with db.fabrica()() as sdb:
        ultimo = await sdb.scalar(select(func.max(Evento.id)).where(Evento.canal == f"sesion:{s}"))
    gen = sesiones.stream_de_mesa(db.fabrica(), uuid.UUID(s), datos["restaurante"].id, 0)
    (trozo,) = await leer(gen, 1)
    assert trozo.startswith(f"id: {ultimo}\n")
    assert len(json.loads(trozo.split("data: ")[1])["carrito"]) == 3
    with pytest.raises(TimeoutError):
        await leer(gen, 1, 0.5)
    await gen.aclose()


async def test_el_stream_termina_cuando_la_mesa_ya_no_se_puede_reabrir(app, datos, mesero, monkeypatch):
    monkeypatch.setattr(tiempo_real, "REVISAR_CADA_S", 0.05)
    monkeypatch.setattr(tiempo_real, "RESPALDO_S", 0.05)
    monkeypatch.setattr(tiempo_real, "INTERVALO_S", 0.05)
    async with cliente(app) as ana:
        s = (await unir(ana, datos, "Ana"))["id"]
    assert (await mesero.post(f"/api/mesero/sesiones/{s}/cerrar", json={})).status_code == 200
    gen = sesiones.stream_de_mesa(db.fabrica(), uuid.UUID(s), datos["restaurante"].id, None)
    with pytest.raises(TimeoutError):  # recién cerrada: todavía la pueden reabrir
        await leer(gen, 9, 0.4)
    await sql("UPDATE sesion_mesa SET cerrada_en = now() - interval '31 minutes'")
    gen = sesiones.stream_de_mesa(db.fabrica(), uuid.UUID(s), datos["restaurante"].id, None)
    async with asyncio.timeout(2):
        assert "event: fin" in [t async for t in gen][-1]


async def test_la_limpieza_borra_solo_lo_viejo(app, datos):
    r = datos["restaurante"].id
    for n in range(5):
        await publicar(r, "cocina:x", n)
    async with db.fabrica()() as s:
        viejos = list(await s.scalars(select(Evento).order_by(Evento.id).limit(4)))
        for e in viejos:
            e.creado_en = datetime.now(timezone.utc) - timedelta(hours=25)
        await s.commit()
    assert await tiempo_real.purgar(db.fabrica(), lote=3) == 4
    async with db.fabrica()() as s:
        assert [e.payload["n"] for e in await s.scalars(select(Evento))] == [4]


async def test_mover_una_mesa_avisa_de_las_dos(app, datos, mesero):
    una, otra = (str(m.id) for m in datos["mesas"])
    s = (await mesero.post(f"/api/mesero/mesas/{una}/abrir")).json()["id"]
    await mesero.post(f"/api/mesero/sesiones/{s}/mover", json={"mesa_id": otra})
    async with db.fabrica()() as sdb:
        ultimo = await sdb.scalar(select(Evento).where(Evento.canal.like("piso:%")).order_by(Evento.id.desc()).limit(1))
        assert set(ultimo.payload["mesas"]) == {una, otra}
        assert (await sdb.get(SesionMesa, uuid.UUID(s))).mesa_id == uuid.UUID(otra)

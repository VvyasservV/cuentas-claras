"""Adivinar contraseñas o códigos se frena, sin dejar fuera a quien sí es."""

import asyncio
import threading
import time

from sqlalchemy import select, text

from app import db, seguridad
from app.modelos import LimiteIntentos
from app.servicios import limites, limpieza
from tests.conftest import cliente, configurar
from tests.test_barrido_aislado import sql


async def fallar(c, veces, email="mesero@prueba.local"):
    return [(await c.post("/api/auth/login", json={"email": email, "password": "no-es"})).status_code for _ in range(veces)]


async def bien(c):
    return (await c.post("/api/auth/login", json={"email": "mesero@prueba.local", "password": "clave-mesero"})).status_code


async def test_el_sexto_intento_en_un_minuto_se_rechaza(app, datos):
    async with cliente(app) as c:
        assert await fallar(c, 6) == [401] * 5 + [429]
        assert await bien(c) == 429
        await sql("UPDATE limite_intentos SET inicio = inicio - interval '61 seconds'")
        assert await bien(c) == 200


async def test_entrar_bien_borra_los_fallos(app, datos):
    async with cliente(app) as c:
        for _ in range(3):
            assert await fallar(c, 4) == [401] * 4
            assert await bien(c) == 200


async def test_los_intentos_a_la_vez_tambien_cuentan(app, datos):
    async with cliente(app) as c:
        r = await asyncio.gather(*(c.post("/api/auth/login", json={"email": "mesero@prueba.local", "password": "no"}) for _ in range(12)))
    assert sorted(x.status_code for x in r) == [401] * 5 + [429] * 7


async def test_probar_muchos_correos_desde_un_lugar_tambien_se_frena(app, datos):
    async with cliente(app) as c:
        codigos = [(await fallar(c, 1, f"u{i}@prueba.local"))[0] for i in range(61)]
    assert codigos == [401] * 60 + [429]


async def test_no_se_guardan_correos_ni_ips(app, datos):
    async with cliente(app) as c:
        await fallar(c, 1)
    async with db.fabrica()() as s:
        claves = " ".join(await s.scalars(select(LimiteIntentos.clave)))
    assert claves and "mesero" not in claves and "127.0.0.1" not in claves


async def test_un_correo_que_no_existe_tarda_lo_mismo_y_no_frena_la_api(app, datos, monkeypatch):
    hilos, a_la_vez, maximo = [], 0, 0
    original, candado = seguridad.verificar_password, threading.Lock()

    def medir(*a):
        nonlocal a_la_vez, maximo
        with candado:
            hilos.append(threading.current_thread())
            a_la_vez += 1
            maximo = max(maximo, a_la_vez)
        time.sleep(0.02)
        try:
            return original(*a)
        finally:
            with candado:
                a_la_vez -= 1

    monkeypatch.setattr(seguridad, "verificar_password", medir)
    async with cliente(app) as c:
        await asyncio.gather(*(fallar(c, 1, f"nadie{i}@prueba.local") for i in range(6)))
    assert len(hilos) == 6 and threading.main_thread() not in hilos and maximo <= 2


async def test_la_ip_sale_de_la_cabecera_configurada(app, datos):
    object.__setattr__(app.state.config, "cabecera_ip", "CF-Connecting-IP")
    async with cliente(app) as c:
        for i in range(61):
            r = await c.post("/api/auth/login", json={"email": f"u{i}@x.mx", "password": "no"}, headers={"CF-Connecting-IP": f"9.9.9.{i}"})
            assert r.status_code == 401


# --- código de la mesa -----------------------------------------------------------------------------


async def test_el_codigo_no_se_puede_adivinar(app, datos, mesero):
    await configurar(pide_codigo_sesion=True)
    url = f"/api/mesas/{datos['mesas'][0].qr_token}/unirse"
    async with cliente(app) as ana, cliente(app) as otro:
        ana_sesion = (await ana.post(url, json={"alias": "Ana"})).json()
        bueno = ana_sesion["codigo_corto"]
        malo = "0000" if bueno != "0000" else "1111"
        codigos = [(await otro.post(url, json={"alias": "X", "codigo": malo})).status_code for _ in range(6)]
        assert codigos == [403] * 5 + [429]
        assert (await otro.post(url, json={"alias": "X", "codigo": bueno})).status_code == 429  # ni con el correcto
        assert (await ana.get(f"/api/sesiones/{ana_sesion['id']}")).status_code == 200  # quien ya está sigue

        mesa = (await mesero.get("/api/mesero/mesas")).json()[0]
        assert mesa["sesion"]["codigo_bloqueado"] is True
        r = await mesero.post(f"/api/mesero/sesiones/{ana_sesion['id']}/codigo")
        assert r.status_code == 200 and r.json()["codigo_bloqueado"] is False and r.json()["codigo_corto"] != bueno
        assert (await otro.post(url, json={"alias": "Beto", "codigo": r.json()["codigo_corto"]})).status_code == 200


async def test_el_bloqueo_del_codigo_vence_solo(app, datos):
    await configurar(pide_codigo_sesion=True)
    url = f"/api/mesas/{datos['mesas'][0].qr_token}/unirse"
    async with cliente(app) as ana, cliente(app) as otro:
        bueno = (await ana.post(url, json={"alias": "Ana"})).json()["codigo_corto"]
        for _ in range(6):
            await otro.post(url, json={"alias": "X"})
        await sql("UPDATE sesion_mesa SET codigo_fallos_desde = codigo_fallos_desde - interval '11 minutes'")
        assert (await otro.post(url, json={"alias": "Beto", "codigo": bueno})).status_code == 200


async def claves():
    async with db.fabrica()() as s:
        return list(await s.scalars(select(LimiteIntentos.clave)))


async def test_los_codigos_de_ip_y_celular_se_borran_aunque_nadie_entre(app):
    async with db.fabrica()() as s:
        await limites.contar(s, limites.limite("k", "ip", "viejo", 5, 1), limites.limite("k", "ip", "nuevo", 5, 1))
        await s.execute(text("UPDATE limite_intentos SET inicio = now() - interval '25 hours' WHERE clave = :c"), {"c": limites.limite("k", "ip", "viejo", 5, 1).clave})
        await s.commit()
    tarea = asyncio.create_task(limpieza.ciclo(db.fabrica))
    try:
        async with asyncio.timeout(5):
            while len(await claves()) > 1:
                await asyncio.sleep(0.02)
    finally:
        tarea.cancel()
    assert await claves() == [limites.limite("k", "ip", "nuevo", 5, 1).clave]

"""Quién puede abrir una mesa, mandar pedidos y entrar como personal, y cómo el dueño lo controla."""

import pytest
from sqlalchemy import select

from app import db, seguridad
from app.modelos import Auditoria, Restaurante, Ronda, SesionStaff, UsuarioStaff
from app.servicios import personal, tiempo_real
from tests.conftest import cliente, configurar
from tests.test_barrido_aislado import sql
from tests.test_pedidos import unir

NUEVA = {"nombre": "Luz", "email": "Luz@Prueba.local", "rol": "mesero", "password": "una-clave-larga"}


async def entrar(c, email, password):
    return await c.post("/api/auth/login", json={"email": email, "password": password})


async def pedir(c, sesion, platillo, cantidad=1):
    url = f"/api/sesiones/{sesion}"
    assert (await c.post(f"{url}/items", json={"platillo_id": platillo, "cantidad": cantidad})).status_code == 201
    return await c.post(f"{url}/rondas")


# --- el QR no basta --------------------------------------------------------------------------------


async def test_un_restaurante_nuevo_pide_autorizacion_y_codigo(app):
    async with db.fabrica()() as s:
        r = Restaurante(nombre="Nuevo", slug="nuevo")
        s.add(r)
        await s.commit()
    assert (r.apertura_sesion, r.pide_codigo_sesion, r.max_unidades_ronda) == ("cliente_autorizado", True, 40)


async def test_sin_autorizar_no_llega_nada_a_cocina(app, datos, menu, mesero):
    await configurar(apertura_sesion="cliente_autorizado")
    async with cliente(app) as ana:
        sesion = (await unir(ana, datos, "Ana"))["id"]
        url = f"/api/sesiones/{sesion}"
        assert (await ana.post(f"{url}/items", json={"platillo_id": menu["pizza"]})).status_code == 409
        assert (await ana.post(f"{url}/rondas")).status_code == 409
        async with db.fabrica()() as s:
            assert (await s.scalars(select(Ronda))).first() is None
        await mesero.post(f"/api/mesero/mesas/{datos['mesas'][0].id}/abrir")
        assert (await pedir(ana, sesion, menu["pizza"])).status_code == 201


async def test_un_pedido_enorme_lo_tiene_que_mandar_el_mesero(app, datos, menu, mesero):
    await configurar(max_unidades_ronda=10)
    async with cliente(app) as ana:
        sesion = (await unir(ana, datos, "Ana"))["id"]
        assert (await pedir(ana, sesion, menu["pizza"], 6)).status_code == 201
        r = await pedir(ana, sesion, menu["pizza"], 5)  # partirlo en dos rondas no lo evita
        assert r.status_code == 409 and "mesero" in r.json()["detail"]
        r = await mesero.post(f"/api/mesero/sesiones/{sesion}/rondas")
        assert r.status_code == 201 and len(r.json()["rondas"]) == 2
        await sql("UPDATE ronda SET enviada_en = now() - interval '20 minutes'")
        assert (await pedir(ana, sesion, menu["pizza"], 9)).status_code == 201


async def test_el_dueno_cambia_el_acceso(dueno, mesero):
    r = await dueno.patch("/api/panel/ajustes", json={"apertura_sesion": "mesero", "pide_codigo_sesion": True, "max_unidades_ronda": 25})
    assert r.status_code == 200
    ajustes = (await dueno.get("/api/panel/config")).json()["ajustes"]
    assert (ajustes["apertura_sesion"], ajustes["pide_codigo_sesion"], ajustes["max_unidades_ronda"]) == ("mesero", True, 25)
    await dueno.patch("/api/panel/ajustes", json={"max_unidades_ronda": None})
    assert (await dueno.get("/api/panel/config")).json()["ajustes"]["max_unidades_ronda"] is None
    assert (await dueno.patch("/api/panel/ajustes", json={"pide_codigo_sesion": None})).status_code == 422
    assert (await dueno.patch("/api/panel/ajustes", json={"max_unidades_ronda": 0})).status_code == 422
    assert (await mesero.patch("/api/panel/ajustes", json={"max_unidades_ronda": 5})).status_code == 403


async def test_quien_ya_esta_en_la_mesa_ve_el_codigo_para_invitar(app, datos):
    await configurar(pide_codigo_sesion=True)
    async with cliente(app) as ana, cliente(app) as beto:
        codigo = (await unir(ana, datos, "Ana"))["codigo_corto"]
        qr = datos["mesas"][0].qr_token
        assert codigo not in (await beto.get(f"/api/mesas/{qr}")).text
        r = await beto.post(f"/api/mesas/{qr}/unirse", json={"alias": "Beto", "codigo": codigo})
        assert r.status_code == 200


async def test_el_piso_muestra_cuanto_lleva_una_mesa_sin_movimiento(app, datos, mesero):
    async with cliente(app) as ana:
        await unir(ana, datos, "Ana")
    await sql("UPDATE sesion_mesa SET abierta_en = now() - interval '5 hours'")
    await sql("UPDATE comensal SET unido_en = now() - interval '3 hours'")
    mesas = (await mesero.get("/api/mesero/mesas")).json()
    assert [m["minutos_sin_movimiento"] for m in mesas] == [180, None]


# --- sesiones del personal -------------------------------------------------------------------------


async def test_salir_invalida_la_cookie_solo_en_ese_dispositivo(app, datos):
    async with cliente(app) as tableta, cliente(app) as celular, cliente(app) as copia:
        for c in (tableta, celular):
            await entrar(c, "mesero@prueba.local", "clave-mesero")
        copia.cookies.set(seguridad.COOKIE_STAFF, tableta.cookies[seguridad.COOKIE_STAFF])
        assert (await copia.get("/api/auth/yo")).status_code == 200
        assert (await tableta.post("/api/auth/logout")).status_code == 204
        assert (await copia.get("/api/auth/yo")).status_code == 401
        assert (await celular.get("/api/auth/yo")).status_code == 200


async def test_una_sesion_vencida_no_entra(mesero):
    await sql("UPDATE sesion_staff SET vence_en = now() - interval '1 second'")
    assert (await mesero.get("/api/auth/yo")).status_code == 401


async def test_desactivar_a_alguien_cierra_sus_sesiones(app, dueno, mesero):
    gente = (await dueno.get("/api/panel/personal")).json()
    m = next(p for p in gente if p["rol"] == "mesero")
    assert "password_hash" not in m
    r = await dueno.patch(f"/api/panel/personal/{m['id']}", json={"activo": False})
    assert r.status_code == 200 and r.json()["activo"] is False
    assert (await mesero.get("/api/mesero/mesas")).status_code == 401
    async with cliente(app) as c:
        assert (await entrar(c, "mesero@prueba.local", "clave-mesero")).status_code == 401
        await dueno.patch(f"/api/panel/personal/{m['id']}", json={"activo": True})
        assert (await mesero.get("/api/mesero/mesas")).status_code == 401  # la cookie vieja no revive
        assert (await entrar(c, "mesero@prueba.local", "clave-mesero")).status_code == 200


async def test_la_pantalla_en_vivo_se_corta_al_desactivar(datos, mesero, monkeypatch):
    monkeypatch.setattr(tiempo_real, "INTERVALO_S", 0.01)
    monkeypatch.setattr(tiempo_real, "PING_CADA_S", 0.02)
    monkeypatch.setattr(tiempo_real, "REVISAR_CADA_S", 0.05)
    async with db.fabrica()() as s:
        m = await s.scalar(select(UsuarioStaff).where(UsuarioStaff.rol == "mesero"))
        sesion = seguridad.leer_staff(mesero.cookies[seguridad.COOKIE_STAFF], "x" * 40)
    gen = tiempo_real.stream(db.fabrica(), [tiempo_real.canal_piso(m.restaurante_id)], 0, vigente=personal.sigue_vigente(sesion))
    assert "event: listo" in await anext(gen) and "event: ping" in await anext(gen)
    await sql("DELETE FROM sesion_staff")
    assert len([x async for x in gen]) < 20  # termina sola


async def test_alta_de_personal(app, dueno, mesero):
    r = await dueno.post("/api/panel/personal", json=NUEVA)
    assert r.status_code == 201 and r.json()["email"] == "luz@prueba.local"
    assert (await dueno.post("/api/panel/personal", json=NUEVA)).status_code == 409
    assert (await dueno.post("/api/panel/personal", json={**NUEVA, "email": "x@prueba.local", "password": "corta"})).status_code == 422
    assert (await dueno.post("/api/panel/personal", json={**NUEVA, "email": "x@prueba.local", "rol": "admin"})).status_code == 422
    assert (await mesero.post("/api/panel/personal", json={**NUEVA, "email": "x@prueba.local"})).status_code == 403
    async with cliente(app) as c:
        assert (await entrar(c, "luz@prueba.local", NUEVA["password"])).json()["rol"] == "mesero"
    async with db.fabrica()() as s:
        registros = [str(a.despues) for a in await s.scalars(select(Auditoria).where(Auditoria.accion.like("personal.%")))]
    assert len(registros) == 1 and NUEVA["password"] not in registros[0]


async def test_cambiar_la_contrasena_cierra_las_demas_sesiones(app, dueno, mesero):
    m = next(p for p in (await dueno.get("/api/panel/personal")).json() if p["rol"] == "mesero")
    assert (await dueno.post(f"/api/panel/personal/{m['id']}/clave", json={"password": "otra-clave-larga"})).status_code == 204
    assert (await mesero.get("/api/auth/yo")).status_code == 401
    async with cliente(app) as c, cliente(app) as otro:
        assert (await entrar(c, "mesero@prueba.local", "clave-mesero")).status_code == 401
        await entrar(otro, "mesero@prueba.local", "otra-clave-larga")
        await entrar(c, "mesero@prueba.local", "otra-clave-larga")
        cambio = {"actual": "otra-clave-larga", "nueva": "la-mia-nada-mas"}
        assert (await c.post("/api/auth/clave", json={**cambio, "actual": "no-es"})).status_code == 403
        assert (await c.post("/api/auth/clave", json=cambio)).status_code == 204
        assert (await c.get("/api/auth/yo")).status_code == 200
        assert (await otro.get("/api/auth/yo")).status_code == 401


@pytest.mark.parametrize("cambio", ["password_hash = 'otro'", "activo = false"])
async def test_quien_va_entrando_no_se_salva_del_cambio(app, datos, monkeypatch, cambio):
    """La contraseña se revisa sin retener la conexión: mientras tanto puede cambiar o perder el acceso."""
    original = personal.clave_correcta

    async def lenta(*args):
        bien = await original(*args)
        await sql(f"UPDATE usuario_staff SET {cambio} WHERE email = 'mesero@prueba.local'")
        return bien

    monkeypatch.setattr(personal, "clave_correcta", lenta)
    async with cliente(app) as c:
        r = await entrar(c, "mesero@prueba.local", "clave-mesero")
        assert r.status_code == 401
        async with db.fabrica()() as s:
            assert (await s.scalars(select(SesionStaff))).first() is None


async def test_el_dueno_no_puede_quedarse_fuera(dueno):
    yo = (await dueno.get("/api/auth/yo")).json()["id"]
    assert (await dueno.patch(f"/api/panel/personal/{yo}", json={"activo": False})).status_code == 409
    assert (await dueno.patch(f"/api/panel/personal/{yo}", json={"rol": "mesero"})).status_code == 409
    assert (await dueno.post(f"/api/panel/personal/{yo}/clave", json={"password": "otra-clave-larga"})).status_code == 409


async def test_no_se_toca_al_personal_de_otro_restaurante(dueno):
    async with db.fabrica()() as s:
        r = Restaurante(nombre="Otro", slug="otro")
        s.add(r)
        await s.flush()
        ajeno = UsuarioStaff(restaurante_id=r.id, email="a@otro.local", nombre="Ajeno", password_hash="x", rol="mesero")
        s.add(ajeno)
        await s.commit()
    assert (await dueno.patch(f"/api/panel/personal/{ajeno.id}", json={"activo": False})).status_code == 404
    assert (await dueno.post(f"/api/panel/personal/{ajeno.id}/clave", json={"password": "otra-clave-larga"})).status_code == 404


# --- arranque --------------------------------------------------------------------------------------


async def test_sin_demo_no_se_siembra_nada(app, monkeypatch, capsys):
    import semilla

    for v in ("DEMO", "DEMO_RESTAURANTE", "DEMO_CLAVE_DUENO", "DEMO_CLAVE_MESERO", "DEMO_CLAVE_COCINA"):
        monkeypatch.delenv(v, raising=False)
    async with db.fabrica()() as s:
        await semilla.sembrar(s)
        assert (await s.scalars(select(Restaurante))).first() is None
        monkeypatch.setenv("DEMO", "1")
        await semilla.sembrar(s, interactivo=False)  # sin contraseñas fijas tampoco: acabarían en el registro
        assert (await s.scalars(select(Restaurante))).first() is None
        for rol in ("DUENO", "MESERO", "COCINA"):
            monkeypatch.setenv(f"DEMO_CLAVE_{rol}", f"clave-{rol}")
        await semilla.sembrar(s, interactivo=False)
        assert (await s.scalar(select(Restaurante.slug))) == "demo"
    assert "clave-DUENO" not in capsys.readouterr().out


async def test_crear_el_primer_dueno(app):
    import crear_dueno

    async with db.fabrica()() as s:
        await crear_dueno.crear(s, "La Fonda de Ñoño", "Inés", "INES@fonda.mx", "una-clave-larga")
        with pytest.raises(ValueError):
            await crear_dueno.crear(s, "Otra", "Inés", "ines@fonda.mx", "una-clave-larga")
        with pytest.raises(ValueError):
            await crear_dueno.crear(s, "Otra", "Inés", "otra@fonda.mx", "corta")
        assert list(await s.scalars(select(Restaurante.slug))) == ["la-fonda-de-nono"]
    async with cliente(app) as c:
        assert (await entrar(c, "ines@fonda.mx", "una-clave-larga")).json()["rol"] == "dueno"

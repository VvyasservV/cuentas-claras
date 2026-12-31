"""El piso y la cocina hacen las mismas consultas con una mesa que con veinte."""

import secrets

import pytest
from sqlalchemy import event, select

from app import db
from app.modelos import Mesa, UsuarioStaff
from app.servicios import pedidos, sesiones
from tests.conftest import cliente


async def ocupar(app, datos, menu, cuantas):
    async with db.fabrica()() as s:
        nuevas = [Mesa(restaurante_id=datos["restaurante"].id, numero=str(100 + n), qr_token=secrets.token_urlsafe(8)) for n in range(cuantas)]
        s.add_all(nuevas)
        await s.commit()
    async with db.fabrica()() as s:
        staff = await s.scalar(select(UsuarioStaff).where(UsuarioStaff.rol == "mesero"))
        ids = [m.id for m in nuevas]
    for i in ids:
        async with cliente(app) as c:
            qr = next(m.qr_token for m in nuevas if m.id == i)
            sesion = (await c.post(f"/api/mesas/{qr}/unirse", json={"alias": "Ana"})).json()["id"]
            assert (await c.post(f"/api/sesiones/{sesion}/items", json={"platillo_id": menu["pizza"]})).status_code == 201
            assert (await c.post(f"/api/sesiones/{sesion}/rondas")).status_code == 201
            await c.post(f"/api/sesiones/{sesion}/items", json={"platillo_id": menu["pizza"], "cantidad": 2})
            await c.post(f"/api/sesiones/{sesion}/division", json={"personas": 2})
    return staff


async def contar(c, ruta):
    consultas = []

    def anotar(*args):
        consultas.append(args[2])

    motor = db.motor().sync_engine
    event.listen(motor, "before_cursor_execute", anotar)
    try:
        r = await c.get(ruta)
        assert r.status_code == 200
    finally:
        event.remove(motor, "before_cursor_execute", anotar)
    return len(consultas), r.json()


@pytest.mark.parametrize("ruta", ["/api/mesero/mesas", "/api/cocina/rondas"])
async def test_mismas_consultas_con_una_mesa_y_con_veinte(app, datos, menu, mesero, ruta):
    await ocupar(app, datos, menu, 1)
    una, _ = await contar(mesero, ruta)
    await sesion_extra(app, datos, menu, 19)
    veinte, filas = await contar(mesero, ruta)
    assert len(filas) >= 20
    assert una == veinte <= 20


async def sesion_extra(app, datos, menu, n):
    async with db.fabrica()() as s:
        await s.execute(Mesa.__table__.update().where(Mesa.numero == "100").values(numero="99"))
        await s.commit()
    await ocupar(app, datos, menu, n)


async def test_el_piso_dice_lo_mismo_que_cada_mesa(app, datos, menu, mesero):
    await ocupar(app, datos, menu, 3)
    piso = (await mesero.get("/api/mesero/mesas")).json()
    ocupadas = [m for m in piso if m["sesion"]]
    assert len(ocupadas) == 3
    for m in ocupadas:
        assert m["sesion"] == (await mesero.get(f"/api/mesero/sesiones/{m['sesion']['id']}")).json()
        assert m["sesion"]["division"]["personas"] == 2 and len(m["sesion"]["rondas"]) == 1


async def test_se_puede_pedir_solo_la_mesa_que_cambio(app, datos, menu, mesero):
    await ocupar(app, datos, menu, 2)
    piso = (await mesero.get("/api/mesero/mesas")).json()
    una = next(m for m in piso if m["sesion"])
    r = await mesero.get("/api/mesero/mesas", params={"mesa": una["id"]})
    assert r.json() == [una]


async def test_sin_mesas_ocupadas_no_falla(app, datos, mesero):
    async with db.fabrica()() as s:
        assert await sesiones.snapshots(s, [], para_staff=True) == {}
        assert await pedidos.tarjetas_cocina(s, []) == []

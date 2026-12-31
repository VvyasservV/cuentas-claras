from sqlalchemy import select

from app import db
from app.modelos import Auditoria, Evento
from tests.conftest import cliente, configurar


async def unir(c, datos, alias, i=0):
    r = await c.post(f"/api/mesas/{datos['mesas'][i].qr_token}/unirse", json={"alias": alias})
    assert r.status_code == 200, r.text
    return r.json()


def porciones(snap, item_id):
    for item in snap["carrito"] + [i for r in snap["rondas"] for i in r["items"]]:
        if item["id"] == item_id:
            return {p["comensal_id"]: p["monto_centavos"] for p in item["porciones"]}
    raise AssertionError("no está el item")


async def test_carrito_compartido(app, datos, menu):
    async with cliente(app) as ana, cliente(app) as beto:
        s = await unir(ana, datos, "Ana")
        await unir(beto, datos, "Beto")
        r = await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"], "cantidad": 2, "notas": " sin aceitunas "})
        assert r.status_code == 201
        snap = (await beto.get(f"/api/sesiones/{s['id']}")).json()
        item = snap["carrito"][0]
        assert (item["nombre"], item["cantidad"], item["importe_centavos"], item["notas"]) == ("pizza", 2, 48000, "sin aceitunas")
        assert porciones(snap, item["id"]) == {s["yo"]: 48000}
        assert snap["cuenta"]["consumo_centavos"] == 0  # el carrito todavía no es cuenta


async def test_guacamole_entre_tres(app, datos, menu):
    async with cliente(app) as ana, cliente(app) as beto, cliente(app) as carlos:
        s = await unir(ana, datos, "Ana")
        b = await unir(beto, datos, "Beto")
        c = await unir(carlos, datos, "Carlos")
        item = (await carlos.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["guacamole"]})).json()["carrito"][0]
        quienes = [{"comensal_id": x["yo"]} for x in (s, b, c)]
        snap = (await carlos.put(f"/api/sesiones/{s['id']}/items/{item['id']}/participantes", json=quienes)).json()
        assert sorted(porciones(snap, item["id"]).values()) == [3000, 3000, 3000]

        # Precio que no se divide exacto: 3 tacos de $85 entre 2, uno con doble parte.
        t = (await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["tacos"], "cantidad": 1})).json()["carrito"][-1]
        snap = (await ana.put(f"/api/sesiones/{s['id']}/items/{t['id']}/participantes",
                              json=[{"comensal_id": s["yo"], "partes": 2}, {"comensal_id": b["yo"]}])).json()
        p = porciones(snap, t["id"])
        assert sum(p.values()) == 8500 and p[s["yo"]] == 5667


async def test_compartir_con_extrano_o_repetido(app, datos, menu):
    async with cliente(app) as ana, cliente(app) as otro:
        s = await unir(ana, datos, "Ana")
        o = await unir(otro, datos, "Otro", i=1)
        item = (await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["guacamole"]})).json()["carrito"][0]
        url = f"/api/sesiones/{s['id']}/items/{item['id']}/participantes"
        assert (await ana.put(url, json=[{"comensal_id": o["yo"]}])).status_code == 422
        assert (await ana.put(url, json=[{"comensal_id": s["yo"]}, {"comensal_id": s["yo"]}])).status_code == 422
        assert (await ana.put(url, json=[])).status_code == 422
        assert (await otro.put(url, json=[{"comensal_id": o["yo"]}])).status_code == 403


async def test_enviar_ronda_llega_a_cocina(app, datos, menu, cocina):
    async with cliente(app) as ana:
        s = await unir(ana, datos, "Ana")
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["tacos"], "cantidad": 3, "notas": "con todo"})
        snap = (await ana.get(f"/api/sesiones/{s['id']}")).json()
        assert (await ana.post(f"/api/sesiones/{s['id']}/rondas", headers={"If-Match": str(snap["version"] - 1)})).status_code == 412
        r = await ana.post(f"/api/sesiones/{s['id']}/rondas", headers={"If-Match": str(snap["version"])})
        assert r.status_code == 201
        snap = r.json()
        assert snap["carrito"] == [] and snap["rondas"][0]["numero"] == 1
        assert snap["cuenta"]["consumo_centavos"] == 25500
        assert (await ana.post(f"/api/sesiones/{s['id']}/rondas")).status_code == 422  # carrito vacío

    tablero = (await cocina.get("/api/cocina/rondas")).json()
    assert len(tablero) == 1
    assert (tablero[0]["mesa"], tablero[0]["estado"], tablero[0]["items"][0]["notas"]) == ("1", "nuevo", "con todo")
    async with db.fabrica()() as sdb:
        tipos = list(await sdb.scalars(select(Evento.tipo).where(Evento.canal.like("cocina:%"))))
    assert tipos == ["ronda.nueva"]


async def test_lo_enviado_ya_no_se_edita(app, datos, menu):
    async with cliente(app) as ana:
        s = await unir(ana, datos, "Ana")
        item = (await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"]})).json()["carrito"][0]
        await ana.post(f"/api/sesiones/{s['id']}/rondas")
        assert (await ana.patch(f"/api/sesiones/{s['id']}/items/{item['id']}", json={"cantidad": 5})).status_code == 409
        assert (await ana.delete(f"/api/sesiones/{s['id']}/items/{item['id']}")).status_code == 409


async def test_editar_y_quitar_en_carrito(app, datos, menu):
    async with cliente(app) as ana:
        s = await unir(ana, datos, "Ana")
        item = (await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"]})).json()["carrito"][0]
        snap = (await ana.patch(f"/api/sesiones/{s['id']}/items/{item['id']}", json={"cantidad": 3})).json()
        assert porciones(snap, item["id"]) == {s["yo"]: 72000}
        snap = (await ana.delete(f"/api/sesiones/{s['id']}/items/{item['id']}")).json()
        assert snap["carrito"] == []


async def test_agotado(app, datos, menu, cocina):
    async with cliente(app) as ana:
        s = await unir(ana, datos, "Ana")
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["guacamole"]})
        assert (await cocina.patch(f"/api/cocina/platillos/{menu['guacamole']}/disponible", json={"disponible": False})).status_code == 200
        r = await ana.post(f"/api/sesiones/{s['id']}/rondas")
        assert r.status_code == 409 and "guacamole" in r.json()["detail"]
        assert (await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["guacamole"]})).status_code == 409
        menu_mesa = (await ana.get(f"/api/mesas/{datos['mesas'][0].qr_token}")).json()["menu"]
        assert {p["nombre"]: p["disponible"] for p in menu_mesa[0]["platillos"]}["guacamole"] is False


async def test_flujo_de_cocina(app, datos, menu, cocina, mesero):
    async with cliente(app) as ana:
        s = await unir(ana, datos, "Ana")
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"]})
        ronda = (await ana.post(f"/api/sesiones/{s['id']}/rondas")).json()["rondas"][0]
        url = f"/api/cocina/rondas/{ronda['id']}"
        assert (await cocina.patch(url, json={"estado": "listo"})).status_code == 409  # no se brinca pasos
        assert (await cocina.patch(url, json={"estado": "preparando"})).json()["estado"] == "preparando"
        assert (await cocina.patch(url, json={"estado": "nuevo"})).status_code == 200  # regresar un paso
        await cocina.patch(url, json={"estado": "preparando"})
        await cocina.patch(url, json={"estado": "listo"})
        assert (await cocina.patch(url, json={"estado": "entregado"})).status_code == 403
        assert (await mesero.post(f"/api/mesero/rondas/{ronda['id']}/entregar")).json()["estado"] == "entregado"
        assert (await cocina.get("/api/cocina/rondas")).json() == []
        assert (await ana.get(f"/api/sesiones/{s['id']}")).json()["rondas"][0]["estado"] == "entregado"


async def test_cancelar_y_cerrar_con_saldo(app, datos, menu, mesero):
    async with cliente(app) as ana:
        s = await unir(ana, datos, "Ana")
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"]})
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["tacos"]})
        snap = (await ana.post(f"/api/sesiones/{s['id']}/rondas")).json()
        pizza = next(i for i in snap["rondas"][0]["items"] if i["nombre"] == "pizza")
    assert (await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": ""})).status_code == 422
    snap = (await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "se quemó"})).json()
    assert snap["cuenta"]["consumo_centavos"] == 8500
    assert (await mesero.post(f"/api/mesero/items/{pizza['id']}/cancelar", json={"motivo": "otra vez"})).status_code == 409

    assert (await mesero.post(f"/api/mesero/sesiones/{s['id']}/cerrar", json={})).status_code == 422
    r = await mesero.post(f"/api/mesero/sesiones/{s['id']}/cerrar", json={"motivo": "pagaron en efectivo"})
    assert r.status_code == 200
    async with db.fabrica()() as sdb:
        acciones = list(await sdb.scalars(select(Auditoria.accion).order_by(Auditoria.id)))
    assert acciones == ["abrir_mesa", "enviar_ronda", "cancelar_item", "cerrar_mesa"]


async def test_mesero_pide_por_comensal_sin_telefono(app, datos, menu, mesero):
    await configurar(comensal_puede_enviar=False)
    mesa = datos["mesas"][0]
    s = (await mesero.post(f"/api/mesero/mesas/{mesa.id}/abrir")).json()
    c = (await mesero.post(f"/api/mesero/sesiones/{s['id']}/comensales", json={"alias": "Señora de rojo"})).json()
    assert (await mesero.post(f"/api/mesero/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"], "comensal_id": "00000000-0000-0000-0000-000000000000"})).status_code == 422
    snap = (await mesero.post(f"/api/mesero/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"], "comensal_id": c["id"]})).json()
    assert porciones(snap, snap["carrito"][0]["id"]) == {c["id"]: 24000}

    async with cliente(app) as ana:
        await unir(ana, datos, "Ana")
        assert (await ana.post(f"/api/sesiones/{s['id']}/rondas")).status_code == 403  # aquí manda el mesero
    snap = (await mesero.post(f"/api/mesero/sesiones/{s['id']}/rondas")).json()
    assert snap["rondas"][0]["numero"] == 1
    assert snap["cuenta"]["por_comensal"][c["id"]]["consumo_centavos"] == 24000


async def test_pedir_algo_mas_reabre_la_cuenta(app, datos, menu):
    async with cliente(app) as ana:
        s = await unir(ana, datos, "Ana")
        await ana.post(f"/api/sesiones/{s['id']}/pedir-cuenta")
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["tacos"]})
        snap = (await ana.post(f"/api/sesiones/{s['id']}/rondas")).json()
        assert snap["estado"] == "abierta"


async def test_agregar_ya_compartido_en_una_llamada(app, datos, menu):
    qr = datos["mesas"][0].qr_token
    async with cliente(app) as a, cliente(app) as b:
        await a.post(f"/api/mesas/{qr}/unirse", json={"alias": "Ana"})
        snap = (await b.post(f"/api/mesas/{qr}/unirse", json={"alias": "Beto"})).json()
        ids = [c["id"] for c in snap["comensales"]]
        r = await a.post(
            f"/api/sesiones/{snap['id']}/items",
            json={"platillo_id": menu["guacamole"], "participantes": [{"comensal_id": i} for i in ids]},
        )
        assert r.status_code == 201, r.text
        item = r.json()["carrito"][0]
        assert sorted(p["monto_centavos"] for p in item["porciones"]) == [4500, 4500]


async def test_cocina_quita_una_ronda_cancelada_completa(app, datos, menu, mesero, cocina):
    async with cliente(app) as ana:
        s = await unir(ana, datos, "Ana")
        await ana.post(f"/api/sesiones/{s['id']}/items", json={"platillo_id": menu["pizza"]})
        snap = (await ana.get(f"/api/sesiones/{s['id']}")).json()
        snap = (await ana.post(f"/api/sesiones/{s['id']}/rondas", headers={"If-Match": str(snap["version"])})).json()
    ronda = snap["rondas"][0]
    ruta = f"/api/cocina/rondas/{ronda['id']}"
    assert (await cocina.patch(ruta, json={"estado": "entregado"})).status_code == 409
    await mesero.post(f"/api/mesero/items/{ronda['items'][0]['id']}/cancelar", json={"motivo": "se fueron"})
    assert (await cocina.patch(ruta, json={"estado": "entregado"})).status_code == 200
    assert (await cocina.get("/api/cocina/rondas")).json() == []

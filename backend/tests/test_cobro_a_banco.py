"""Cobro que llega como notificación al banco del comensal: se paga sin escanear nada."""

import dataclasses
import json
import logging
import re

import pytest
import pytest_asyncio
from sqlalchemy import text

from app import db
from app.main import crear_app
from tests.conftest import cliente, configurar
from tests.test_cobro_codi import cuenta, mesa, pagar, simulado  # noqa: F401
from tests.test_conciliacion import barrer, conectado, idc_de, mandar  # noqa: F401

CELULAR = "5512345678"


@pytest_asyncio.fixture
async def banco(conectado):  # noqa: F811
    await configurar(cobro_a_banco=True)
    return conectado


async def a_mi_banco(m, quien="ana", **extra):
    return await pagar(m, quien, telefono=CELULAR, **extra)


async def vencer():
    async with db.fabrica()() as s:
        await s.execute(text("UPDATE pago SET expira_en = now() - interval '1 minute' WHERE estado = 'pendiente'"))
        await s.commit()


async def test_se_paga_con_la_notificacion(banco):  # noqa: F811
    r = await a_mi_banco(banco, propina_porcentaje=10)
    assert r.status_code == 201, r.text
    pago = r.json()
    assert (pago["estado"], pago["canal"], pago["total_centavos"]) == ("pendiente", "banco", 26400)
    assert not pago.get("qr_string")
    evento = simulado(banco).simular_pago(idc_de(banco, pago["id"]))
    assert (await mandar(banco, evento)).json()["resultado"] == "pagado"
    assert (await cuenta(banco))["pagado_centavos"] == 24000


async def test_si_no_llega_el_webhook_el_barrido_lo_encuentra(banco):  # noqa: F811
    ana, beto = (await a_mi_banco(banco)).json(), (await a_mi_banco(banco, "beto")).json()
    simulado(banco).simular_pago(idc_de(banco, ana["id"]))
    await vencer()
    r = await barrer(banco)
    assert (r["pagados"], r["expirados"]) == (1, 1)
    ver = await banco["beto"].get(f"/api/sesiones/{banco['sesion']}/pagos/{beto['id']}")
    assert ver.json()["estado"] == "expirado"


async def test_cancelar_pregunta_antes_si_ya_se_pago(banco):  # noqa: F811
    pago = (await a_mi_banco(banco)).json()
    ruta = f"/api/sesiones/{banco['sesion']}/pagos/{pago['id']}/cancelar"
    simulado(banco).simular_pago(idc_de(banco, pago["id"]))
    assert (await banco["ana"].post(ruta)).json()["estado"] == "pagado"
    otro = (await a_mi_banco(banco, "beto")).json()
    r = await banco["beto"].post(f"/api/sesiones/{banco['sesion']}/pagos/{otro['id']}/cancelar")
    assert r.json()["estado"] == "cancelado"


async def test_el_celular_no_se_guarda_ni_se_registra(banco, caplog):  # noqa: F811
    caplog.set_level(logging.DEBUG)
    assert (await a_mi_banco(banco)).status_code == 201
    async with db.fabrica()() as s:
        for tabla in ("pago", "auditoria", "evento", "comensal", "limite_intentos"):
            filas = (await s.execute(text(f"SELECT row_to_json(t)::text FROM {tabla} t"))).scalars()
            assert CELULAR not in "".join(filas), tabla
    propios = [r.getMessage() for r in caplog.records if r.name.startswith("cuentas")]
    assert CELULAR not in json.dumps(propios)


async def test_queda_detras_de_una_opcion(conectado):  # noqa: F811
    r = await a_mi_banco(conectado)
    assert r.status_code == 409 and "QR" in r.json()["detail"]
    assert (await pagar(conectado, "ana")).status_code == 201


async def test_el_dueno_lo_enciende_y_el_comensal_se_entera(conectado, datos):  # noqa: F811
    ver = lambda: conectado["ana"].get(f"/api/mesas/{datos['mesas'][0].qr_token}")  # noqa: E731
    assert (await ver()).json()["cobro_a_banco"] is False
    r = await conectado["dueno"].put("/api/panel/pey", json={"cobro_a_banco": True})
    assert r.json()["cobro_a_banco"] is True
    assert (await ver()).json()["cobro_a_banco"] is True


@pytest.mark.parametrize("telefono", ["123", "55 1234 567", "abcdefghij", "+15551234567"])
async def test_celular_invalido(banco, telefono):  # noqa: F811
    r = await pagar(banco, "ana", telefono=telefono)
    assert r.status_code == 422
    assert telefono not in r.text  # el error no repite el número


async def test_no_deja_pedir_muchos_cobros_a_un_celular_ajeno(banco):  # noqa: F811
    codigos = []
    for _ in range(6):
        r = await a_mi_banco(banco)
        codigos.append(r.status_code)
        if r.status_code == 201:
            await banco["ana"].post(f"/api/sesiones/{banco['sesion']}/pagos/{r.json()['id']}/cancelar")
    assert codigos == [201] * 5 + [429]


async def test_simular_solo_existe_en_modo_simulado(banco, cfg, datos):  # noqa: F811
    pago = (await a_mi_banco(banco)).json()
    assert (await banco["ana"].get(f"/api/mesas/{datos['mesas'][0].qr_token}")).json()["simulado"] is True
    assert (await banco["beto"].post(f"/api/dev/pagos/{pago['id']}/simular")).status_code == 404  # no es suyo
    r = await banco["ana"].post(f"/api/dev/pagos/{pago['id']}/simular")
    assert r.status_code == 200, r.text
    assert (await cuenta(banco))["pagado_centavos"] == 24000
    en_vivo = crear_app(dataclasses.replace(cfg, pey_modo="live", barrido_s=0))
    async with cliente(en_vivo) as c:
        assert (await c.post(f"/api/dev/pagos/{pago['id']}/simular")).status_code == 404


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-")


async def test_los_errores_de_dinero_se_entienden(banco, dueno):  # noqa: F811
    r = await pagar(banco, "ana", opcion="otra_cantidad", monto=9_999_00)
    assert r.status_code == 409 and "$325.00" in r.json()["detail"]
    await a_mi_banco(banco)
    snap = (await banco["ana"].get(f"/api/sesiones/{banco['sesion']}")).json()
    pizza = snap["rondas"][0]["items"][0]["id"]
    r = await banco["ana"].put(
        f"/api/sesiones/{banco['sesion']}/items/{pizza}/participantes", json=[{"comensal_id": banco["beto_id"], "partes": 1}]
    )
    assert r.status_code == 409
    assert "Ana" in r.json()["detail"] and "$240.00" in r.json()["detail"] and not UUID.search(r.json()["detail"])
    r = await dueno.post(
        f"/api/panel/sesiones/{banco['sesion']}/devoluciones",
        json={"comensal_id": banco["ana_id"], "monto_centavos": 8500, "referencia": "F-1", "motivo": "prueba"},
    )
    assert r.status_code == 409 and "$0.00" in r.json()["detail"]


async def test_el_qr_de_una_mesa_que_se_movio_lleva_a_la_misma_cuenta(app, datos, mesero):  # noqa: F811
    from tests.test_pedidos import unir

    vieja, nueva = datos["mesas"]
    async with cliente(app) as ana, cliente(app) as extrano:
        s = await unir(ana, datos, "Ana")
        assert (await ana.get(f"/api/mesas/{vieja.qr_token}")).json()["movida"] is False
        r = await mesero.post(f"/api/mesero/sesiones/{s['id']}/mover", json={"mesa_id": str(nueva.id)})
        assert r.status_code == 200
        d = (await ana.get(f"/api/mesas/{vieja.qr_token}")).json()
        assert (d["sesion"]["id"], d["mesa"]["numero"], d["movida"]) == (s["id"], "2", True)
        d = (await extrano.get(f"/api/mesas/{vieja.qr_token}")).json()
        assert (d["sesion"], d["mesa"]["numero"], d["sesion_activa"]) == (None, "1", False)


async def test_escanear_otra_mesa_a_proposito_no_regresa_a_la_anterior(app, datos):
    from tests.test_pedidos import unir

    async with cliente(app) as ana:
        await unir(ana, datos, "Ana")
        d = (await ana.get(f"/api/mesas/{datos['mesas'][1].qr_token}")).json()
        assert (d["sesion"], d["mesa"]["numero"]) == (None, "2")


async def test_miniatura_de_la_foto(dueno, app):
    from tests.test_imagenes import WEBP

    chica = WEBP + b"chica"
    tipo = {"content-type": "image/webp"}
    url = (await dueno.post("/api/panel/imagenes", content=WEBP, headers=tipo)).json()["url"]
    async with cliente(app) as c:
        assert (await c.get(f"{url}?ancho=320")).content == WEBP  # las fotos de antes no tienen miniatura
        assert (await dueno.put(f"/api/panel{url.removeprefix('/api')}/chica", content=chica, headers=tipo)).status_code == 204
        assert (await c.get(f"{url}?ancho=320")).content == chica
        assert (await c.get(url)).content == WEBP
        assert (await c.put(f"/api/panel{url.removeprefix('/api')}/chica", content=chica, headers=tipo)).status_code == 401


async def test_el_frontend_se_entrega_comprimido(cfg, tmp_path):
    import gzip

    from tests.test_frontend_estatico import _cliente

    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets" / "app-1.js").write_text("console.log(1)")
    (tmp_path / "assets" / "app-1.js.gz").write_bytes(gzip.compress(b"console.log(1)"))
    async with _cliente(cfg, tmp_path) as c:
        r = await c.get("/assets/app-1.js", headers={"accept-encoding": "gzip"})
        assert r.headers["content-encoding"] == "gzip" and r.text == "console.log(1)"
        assert "javascript" in r.headers["content-type"] and "accept-encoding" in r.headers["vary"].lower()
        r = await c.get("/assets/app-1.js", headers={"accept-encoding": "identity"})
        assert "content-encoding" not in r.headers and r.text == "console.log(1)"

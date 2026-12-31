"""El aviso de privacidad: quién responde por los datos, y que llegue a quien se sienta a la mesa."""

import dataclasses

import pytest

from app.main import crear_app
from tests.conftest import cliente

FONDA = {"nombre": "Fonda de Prueba, S.A. de C.V.", "domicilio": "Calle Inventada 1, Centro, 00000, Ciudad de Prueba", "contacto": "datos@fonda.example"}


async def test_el_dueno_dice_quien_responde_y_la_mesa_lo_recibe(app, dueno, datos):
    url = f"/api/mesas/{datos['mesas'][0].qr_token}"
    async with cliente(app) as c:
        assert (await c.get(url)).json()["aviso"] == {"slug": "prueba", "responsable": None}
        assert (await dueno.put("/api/panel/privacidad", json=FONDA)).json() == FONDA
        assert (await c.get(url)).json()["aviso"] == {"slug": "prueba", "responsable": FONDA}
        assert (await c.get("/api/privacidad/prueba")).json() == {"restaurante": "Prueba", "responsable": FONDA, "plataforma": None}
    assert (await dueno.get("/api/panel/privacidad")).json() == FONDA


@pytest.mark.parametrize("cambio", [{"nombre": "  "}, {"domicilio": "aquí"}, {"contacto": "luego te digo"}, {"contacto": "a@b"}])
async def test_un_aviso_a_medias_no_se_guarda(dueno, cambio):
    assert (await dueno.put("/api/panel/privacidad", json=FONDA | cambio)).status_code == 422
    assert (await dueno.get("/api/panel/privacidad")).json() is None


async def test_el_contacto_puede_ser_un_telefono(dueno):
    r = await dueno.put("/api/panel/privacidad", json=FONDA | {"contacto": " 55 0000 0000 "})
    assert r.status_code == 200 and r.json()["contacto"] == "55 0000 0000"


async def test_solo_el_dueno_lo_cambia(app, datos):
    async with cliente(app) as c:
        assert (await c.put("/api/panel/privacidad", json=FONDA)).status_code == 401
        await c.post("/api/auth/login", json={"email": "mesero@prueba.local", "password": "clave-mesero"})
        assert (await c.put("/api/panel/privacidad", json=FONDA)).status_code == 403


async def test_un_restaurante_que_no_existe(app, datos):
    async with cliente(app) as c:
        assert (await c.get("/api/privacidad/otro")).status_code == 404


@pytest.mark.parametrize("falta", [None, "privacidad_domicilio"])
async def test_quien_opera_la_plataforma_sale_solo_si_esta_completo(app, cfg, datos, falta):
    puesto = {"privacidad_responsable": "Persona de Prueba", "privacidad_domicilio": FONDA["domicilio"], "privacidad_contacto": "hola@plataforma.example"}
    if falta:
        puesto[falta] = ""
    async with cliente(crear_app(dataclasses.replace(cfg, **puesto))) as c:
        plataforma = (await c.get("/api/privacidad")).json()["plataforma"]
    assert plataforma == (None if falta else {"nombre": "Persona de Prueba", "domicilio": FONDA["domicilio"], "contacto": "hola@plataforma.example"})

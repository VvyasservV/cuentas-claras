"""Cabeceras de seguridad, documentación cerrada en producción y cuerpos con tope."""

import dataclasses

import httpx
import pytest

from app.main import crear_app
from tests.conftest import cliente


def sitio(cfg, carpeta, seguras):
    (carpeta / "assets").mkdir()
    (carpeta / "index.html").write_text("<html>app</html>")
    (carpeta / "assets" / "app-1.js").write_text("console.log(1)")
    app = crear_app(dataclasses.replace(cfg, frontend_dir=str(carpeta), barrido_s=0, cookies_seguras=seguras))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba")


@pytest.mark.parametrize("ruta", ["/", "/mesa/abc", "/assets/app-1.js", "/api/salud", "/api/no-existe"])
async def test_todas_las_respuestas_llevan_cabeceras(app, cfg, tmp_path, ruta):
    async with sitio(cfg, tmp_path, True) as c:
        h = (await c.get(ruta)).headers
    csp = h["content-security-policy"]
    assert "default-src 'self'" in csp and "frame-ancestors 'none'" in csp and "script-src" not in csp.replace("script-src 'self'", "")
    assert h["referrer-policy"] == "same-origin" and h["x-content-type-options"] == "nosniff"
    assert "max-age=" in h["strict-transport-security"]
    assert "access-control-allow-origin" not in h


async def test_la_documentacion_solo_existe_en_desarrollo(cfg, tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    async with sitio(cfg, tmp_path / "a", True) as c:
        for ruta in ("/docs", "/redoc", "/openapi.json"):
            assert "swagger" not in (await c.get(ruta)).text.lower() and "openapi" not in (await c.get(ruta)).text.lower()
    async with sitio(cfg, tmp_path / "b", False) as c:
        r = await c.get("/openapi.json")
        assert r.status_code == 200 and "strict-transport-security" not in r.headers


def trozos(cuenta, veces=640, tam=65_536):
    async def generar():
        for _ in range(veces):
            cuenta.append(1)
            yield b"\x00" * tam

    return generar()


async def test_una_imagen_sin_tamano_declarado_se_corta_al_pasarse(dueno):
    leidos = []
    r = await dueno.post("/api/panel/imagenes", content=trozos(leidos), headers={"content-type": "image/png"})
    assert r.status_code == 413 and len(leidos) <= 26  # 1.5 MB, no 40


async def test_el_webhook_publico_tambien_tiene_tope(app, datos, dueno):
    await dueno.put("/api/panel/pey", json={"webhook_secret": "whsec_" + "a" * 32})
    leidos = []
    async with cliente(app) as c:
        r = await c.post(f"/api/webhooks/pey/{datos['restaurante'].id}", content=trozos(leidos))
    assert r.status_code == 413 and len(leidos) <= 3

"""El contenedor de producción sirve el frontend compilado desde FastAPI."""

import dataclasses

import httpx

from app.main import crear_app


def _cliente(cfg, carpeta):
    app = crear_app(dataclasses.replace(cfg, frontend_dir=str(carpeta), barrido_s=0))
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://prueba")


async def test_sirve_index_assets_y_rutas_de_react(cfg, tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets" / "app-1.js").write_text("console.log(1)")
    (tmp_path.parent / "secreto.txt").write_text("no")
    async with _cliente(cfg, tmp_path) as c:
        r = await c.get("/")
        assert r.status_code == 200 and "app" in r.text
        r = await c.get("/assets/app-1.js")
        assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
        # Las rutas de React caen en index.html
        r = await c.get("/mesa/abc123")
        assert r.status_code == 200 and "app" in r.text
        # No se sale de la carpeta
        r = await c.get("/..%2Fsecreto.txt")
        assert "no" != r.text
        # Una ruta /api que no existe sigue siendo 404 y no index.html
        r = await c.get("/api/no-existe")
        assert r.status_code == 404


async def test_sin_frontend_solo_api(cfg, tmp_path):
    async with _cliente(cfg, tmp_path / "vacia") as c:
        assert (await c.get("/mesa/abc")).status_code == 404

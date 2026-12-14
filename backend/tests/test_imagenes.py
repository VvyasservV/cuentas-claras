"""El dueño sube fotos (platillos, fondo, portada, logo) y el comensal las ve."""

from conftest import cliente

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
WEBP = b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 32


async def test_subir_y_servir_imagen(app, datos, dueno):
    r = await dueno.post("/api/panel/imagenes", content=WEBP, headers={"content-type": "image/webp"})
    assert r.status_code == 201, r.text
    url = r.json()["url"]
    async with cliente(app) as c:  # sin sesión: el menú es público
        r = await c.get(url)
    assert r.status_code == 200 and r.content == WEBP
    assert r.headers["content-type"] == "image/webp"
    assert "immutable" in r.headers["cache-control"]


async def test_rechaza_lo_que_no_es_imagen(app, datos, dueno):
    r = await dueno.post("/api/panel/imagenes", content=b"<svg onload=alert(1)>", headers={"content-type": "image/svg+xml"})
    assert r.status_code == 415
    r = await dueno.post("/api/panel/imagenes", content=b"no soy png", headers={"content-type": "image/png"})
    assert r.status_code == 415
    r = await dueno.post("/api/panel/imagenes", content=PNG + b"\x00" * 1_600_000, headers={"content-type": "image/png"})
    assert r.status_code == 413


async def test_solo_el_dueno_sube(app, datos, mesero):
    r = await mesero.post("/api/panel/imagenes", content=PNG, headers={"content-type": "image/png"})
    assert r.status_code == 403


async def test_foto_subida_en_platillo_y_fondo_en_la_marca(app, datos, dueno, menu):
    url = (await dueno.post("/api/panel/imagenes", content=PNG, headers={"content-type": "image/png"})).json()["url"]
    platillos = (await dueno.get("/api/panel/menu")).json()["platillos"]
    r = await dueno.patch(f"/api/panel/platillos/{platillos[0]['id']}", json={"foto_url": url})
    assert r.status_code == 200 and r.json()["foto_url"] == url
    r = await dueno.patch(f"/api/panel/platillos/{platillos[0]['id']}", json={"foto_url": "javascript:alert(1)"})
    assert r.status_code == 422
    r = await dueno.put("/api/panel/marca", json={"fondo": {"imagen_url": url, "velo": 55, "patron": "puntos"}, "animaciones": {"entrada": "cascada", "celebrar_pago": "emoji", "emoji_celebracion": "🌮"}, "diseno": {"tarjetas": "cuadricula"}})
    assert r.status_code == 200, r.text
    qr = datos["mesas"][0].qr_token
    async with cliente(app) as c:
        marca = (await c.get(f"/api/mesas/{qr}")).json()["marca"]
    assert marca["fondo"]["imagen_url"] == url and marca["animaciones"]["emoji_celebracion"] == "🌮" and marca["diseno"]["tarjetas"] == "cuadricula"

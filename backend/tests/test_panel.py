from app.servicios import marca as marcas
from conftest import cliente


def test_marca_por_defecto_es_completa_y_legible():
    m = marcas.marca_de({})
    pub = m.publica()
    assert pub["colores"]["acento"] == "#D9481C"
    assert pub["familias"] == {"display": "Instrument Serif", "texto": "Figtree"}
    assert marcas.contraste(m.colores.tinta, m.colores.fondo) >= 4.5


def test_paleta_libre_avisa_pero_no_bloquea():
    import pytest
    from pydantic import ValidationError

    m = marcas.Marca.model_validate({"colores": {"fondo": "#FFFFFF", "superficie": "#FFFFFF", "tinta": "#DDDDDD"}})
    assert m.publica()["avisos"] == ["El texto no se lee bien sobre el fondo o las tarjetas"]
    with pytest.raises(ValidationError, match="#RRGGBB"):
        marcas.Marca.model_validate({"colores": {"acento": "rojo"}})
    with pytest.raises(ValidationError, match="#RRGGBB"):
        marcas.Marca.model_validate({"colores": {"precio": "verde"}})


def test_marca_acepta_imagenes_propias_o_https_y_nada_mas():
    import pytest
    from pydantic import ValidationError

    propia = "/api/imagenes/0b7c1c5e-8d55-4c47-9d3a-1f6a2b3c4d5e"
    m = marcas.Marca.model_validate({"fondo": {"imagen_url": propia, "velo": 40}, "portada_url": "https://ejemplo.mx/p.jpg", "logo_url": propia})
    assert m.fondo.imagen_url == propia and m.fondo.velo == 40
    for mala in ("javascript:alert(1)", "http://inseguro.mx/a.png", "/api/otra/cosa", "https://a b"):
        with pytest.raises(ValidationError):
            marcas.Marca.model_validate({"portada_url": mala})
    with pytest.raises(ValidationError):
        marcas.Marca.model_validate({"animaciones": {"entrada": "explotar"}})
    with pytest.raises(ValidationError):
        marcas.Marca.model_validate({"diseno": {"tamano_texto": 300}})


def test_impresion_calcula_columnas():
    assert marcas.impresion_de({"ancho_mm": 58}).columnas == 32
    assert marcas.impresion_de({}).columnas == 48


async def test_dueno_cambia_marca_y_el_comensal_la_ve(app, datos, dueno):
    tema = {
        "giro": "taqueria",
        "colores": {"fondo": "#111111", "superficie": "#1C1C1C", "tinta": "#F5F0E6", "acento": "#F2B705", "sobre_acento": "#111111"},
        "fuentes": "moderna",
        "textos": {"saludo": "¿De qué van a querer?"},
        "propinas": [15, 10, 0, 10],
    }
    r = await dueno.put("/api/panel/marca", json=tema)
    assert r.status_code == 200, r.text
    assert r.json()["propinas"] == [0, 10, 15]

    async with cliente(app) as c:
        mesa = (await c.get(f"/api/mesas/{datos['mesas'][0].qr_token}")).json()
    assert mesa["marca"]["giro"] == "taqueria"
    assert mesa["marca"]["colores"]["acento"] == "#F2B705"
    assert mesa["marca"]["familias"]["display"] == "Bricolage Grotesque"
    assert mesa["marca"]["textos"]["saludo"] == "¿De qué van a querer?"
    assert mesa["marca"]["textos"]["palabra_mesa"] == "Mesa"


async def test_solo_el_dueno_cambia_la_marca(mesero):
    r = await mesero.put("/api/panel/marca", json={})
    assert r.status_code == 403
    # Pero todo el equipo puede leer la config (la cocina la necesita para imprimir).
    r = await mesero.get("/api/panel/config")
    assert r.status_code == 200
    assert r.json()["impresion"]["columnas"] == 48


async def test_dueno_configura_impresora(dueno):
    r = await dueno.put("/api/panel/impresion", json={"ancho_mm": 58, "copias_comanda": 2, "encabezado": "Taquería El Güero"})
    assert r.status_code == 200
    assert r.json()["columnas"] == 32
    cfg = (await dueno.get("/api/panel/config")).json()
    assert cfg["impresion"]["copias_comanda"] == 2
    r = await dueno.put("/api/panel/impresion", json={"ancho_mm": 70})
    assert r.status_code == 422


async def test_dueno_arma_menu_y_mesas(app, dueno):
    cat = (await dueno.post("/api/panel/categorias", json={"nombre": "Tacos"})).json()
    r = await dueno.post("/api/panel/platillos", json={"categoria_id": cat["id"], "nombre": "Pastor", "precio_centavos": 2500})
    assert r.status_code == 201
    pid = r.json()["id"]
    r = await dueno.patch(f"/api/panel/platillos/{pid}", json={"precio_centavos": 2800, "disponible": False})
    assert r.json()["precio_centavos"] == 2800 and r.json()["disponible"] is False
    assert (await dueno.post("/api/panel/platillos", json={"categoria_id": cat["id"], "nombre": "X", "precio_centavos": 0})).status_code == 422

    mesa = (await dueno.post("/api/panel/mesas", json={"numero": "Terraza 1"})).json()
    nuevo = (await dueno.post(f"/api/panel/mesas/{mesa['id']}/nuevo-qr")).json()
    assert nuevo["qr_token"] != mesa["qr_token"]
    async with cliente(app) as c:
        assert (await c.get(f"/api/mesas/{mesa['qr_token']}")).status_code == 404
        menu = (await c.get(f"/api/mesas/{nuevo['qr_token']}")).json()["menu"]
    tacos = next(x for x in menu if x["nombre"] == "Tacos")
    assert tacos["platillos"][0]["precio_centavos"] == 2800

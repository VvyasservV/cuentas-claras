"""La marca de cada restaurante: qué se puede elegir, qué se rechaza y que lo viejo siga viéndose igual."""

import json
from pathlib import Path
from typing import get_args

import pytest
from pydantic import ValidationError

from app.servicios.marca import FAMILIAS, Marca, marca_de

FRONT = Path(__file__).resolve().parents[2] / "frontend" / "src"


def test_una_marca_de_antes_se_ve_igual():
    m = marca_de({"colores": {"fondo": "#141210"}, "diseno": {"foto_forma": "redonda"}}).publica()
    assert m["diseno"]["foto_forma"] == "redonda"
    assert m["estilo"]["ventana"] == "hoja" and m["estilo"]["carga"] == "circulo" and m["estilo"]["bienvenida"] == "ninguna"
    assert m["marca_agua"]["tipo"] == "ninguna"
    assert m["familias"] == {"display": "Instrument Serif", "texto": "Figtree"}


def test_la_letra_de_titulos_y_la_de_texto_se_eligen_por_separado():
    m = marca_de({"fuentes": "clasica", "letra": {"titulos": "Pacifico"}}).publica()
    assert m["familias"] == {"display": "Pacifico", "texto": "Figtree"}


@pytest.mark.parametrize("cambio", [
    {"estilo": {"ventana": "}body{display:none"}},
    {"letra": {"titulos": "Comic Sans"}},
    {"letra": {"texto": "Pacifico"}},  # una cursiva no se lee en párrafos
    {"fondo": {"patron_fuerza": 500}},
    {"marca_agua": {"tipo": "imagen", "imagen_url": "javascript:alert(1)"}},
    {"marca_agua": {"tipo": "imagen", "imagen_url": 'https://x.mx/a.png");}'}},
    {"marca_agua": {"opacidad": 80}},  # taparía el menú
    {"marca_agua": {"texto": "x" * 41}},
])
def test_lo_que_rompe_la_pantalla_no_se_guarda(cambio):
    with pytest.raises(ValidationError):
        Marca.model_validate(cambio)


def _catalogo() -> dict:
    return json.loads((FRONT / "negocio" / "opciones.json").read_text())


def test_el_editor_ofrece_exactamente_lo_que_el_servidor_acepta():
    for grupo, opciones in _catalogo().items():
        modelo = Marca.model_fields[grupo].annotation
        for clave, campo in opciones.items():
            assert set(campo["opciones"]) == set(get_args(modelo.model_fields[clave].annotation)), f"{grupo}.{clave}"
    estilo = Marca.model_fields["estilo"].annotation
    assert set(_catalogo()["estilo"]) == set(estilo.model_fields)


def test_los_estilos_listos_son_validos():
    listos = json.loads((FRONT / "negocio" / "estilos.json").read_text())
    assert len(listos) >= 12
    for e in listos:
        m = Marca.model_validate(e["marca"])
        assert m.publica()["avisos"] == [], f"{e['nombre']}: un estilo listo debe leerse bien"


def test_las_letras_son_las_mismas_en_los_dos_lados():
    codigo = (FRONT / "fuentes.ts").read_text() + (FRONT / "fuentesExtra.ts").read_text()
    assert [f for f in FAMILIAS if f'"{f}"' not in codigo and f"  {f}:" not in codigo] == []

"""Marca e impresión configurables por restaurante.

Todo vive en dos columnas JSONB del restaurante. Aquí se validan y se completan con
valores por defecto, así el frontend siempre recibe un tema completo aunque el dueño
solo haya cambiado el color de acento.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

# Parejas de letra que se cargan en el frontend. Solo se aceptan estas para no
# depender de fuentes arbitrarias que el navegador no tenga.
FUENTES = {
    "clasica": {"display": "Instrument Serif", "texto": "Figtree"},
    "moderna": {"display": "Bricolage Grotesque", "texto": "Figtree"},
    "rustica": {"display": "Fraunces", "texto": "Work Sans"},
    "minimal": {"display": "Figtree", "texto": "Figtree"},
}

GIROS = ("restaurante", "taqueria", "cafeteria", "bar", "sushi", "pizzeria", "panaderia", "food_truck", "otro")


def _luminancia(hex_: str) -> float:
    canales = []
    for i in (1, 3, 5):
        c = int(hex_[i : i + 2], 16) / 255
        canales.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    r, g, b = canales
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contraste(a: str, b: str) -> float:
    la, lb = sorted((_luminancia(a), _luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


class Colores(BaseModel):
    fondo: str = "#F4EDE1"
    superficie: str = "#FFFBF4"
    tinta: str = "#1C1A17"
    acento: str = "#D9481C"
    sobre_acento: str = "#FFF6EE"

    @field_validator("*")
    @classmethod
    def _hex(cls, v: str) -> str:
        if not HEX.match(v):
            raise ValueError("Usa un color en formato #RRGGBB")
        return v.upper()

    @model_validator(mode="after")
    def _legible(self) -> "Colores":
        # WCAG AA: 4.5 para texto normal. Si no, el menú se vuelve ilegible en el celular.
        if contraste(self.tinta, self.fondo) < 4.5 or contraste(self.tinta, self.superficie) < 4.5:
            raise ValueError("El color del texto no se lee bien sobre el fondo")
        if contraste(self.sobre_acento, self.acento) < 3:
            raise ValueError("El texto de los botones no se lee bien sobre el color de acento")
        return self


class Textos(BaseModel):
    saludo: str = Field(default="¿Qué se les antoja?", max_length=60)
    subtitulo: str = Field(default="Todo lo que pidan cae en la cuenta de la mesa.", max_length=120)
    palabra_mesa: str = Field(default="Mesa", max_length=20)
    gracias: str = Field(default="¡Gracias por venir!", max_length=80)


class Marca(BaseModel):
    giro: Literal[GIROS] = "restaurante"  # type: ignore[valid-type]
    colores: Colores = Colores()
    fuentes: Literal[tuple(FUENTES)] = "clasica"  # type: ignore[valid-type]
    logo_url: HttpUrl | None = None
    radio: Literal["suave", "redondo", "recto"] = "redondo"
    textos: Textos = Textos()
    propinas: list[int] = Field(default=[0, 10, 15], max_length=5)
    mostrar_fotos: bool = True

    @field_validator("propinas")
    @classmethod
    def _propinas(cls, v: list[int]) -> list[int]:
        if any(p < 0 or p > 50 for p in v):
            raise ValueError("Cada propina sugerida va de 0 a 50 %")
        return sorted(set(v))

    def publica(self) -> dict:
        datos = self.model_dump(mode="json")
        datos["familias"] = FUENTES[self.fuentes]
        return datos


class Impresion(BaseModel):
    """Cómo se imprime en la impresora térmica (ESC/POS) desde la tableta del negocio."""

    ancho_mm: Literal[58, 80] = 80
    comanda_automatica: bool = True
    copias_comanda: int = Field(default=1, ge=1, le=3)
    imprimir_cuenta_al_pedirla: bool = False
    encabezado: str = Field(default="", max_length=200)
    pie: str = Field(default="Gracias por su visita", max_length=200)
    rfc: str = Field(default="", max_length=13)
    cortar_papel: bool = True
    abrir_cajon: bool = False

    @property
    def columnas(self) -> int:
        # Fuente A estándar: 32 caracteres en 58 mm, 48 en 80 mm.
        return 32 if self.ancho_mm == 58 else 48


def marca_de(datos: dict | None) -> Marca:
    return Marca.model_validate(datos or {})


def impresion_de(datos: dict | None) -> Impresion:
    return Impresion.model_validate(datos or {})

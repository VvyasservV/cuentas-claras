"""Marca e impresión configurables por restaurante.

Todo vive en dos columnas JSONB del restaurante. Aquí se validan y se completan con
valores por defecto, así el frontend siempre recibe un tema completo aunque el dueño
solo haya cambiado el color de acento.
"""

from __future__ import annotations

import re
from typing import Literal

from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, field_validator

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")
_URL_IMAGEN = re.compile(r"^(https://\S{1,2000}|/api/imagenes/[0-9a-f-]{36})$")


def _url_imagen(v: str) -> str:
    """Una imagen subida aquí (/api/imagenes/<id>) o un enlace https externo."""
    if not _URL_IMAGEN.match(v):
        raise ValueError("Usa una imagen subida aquí o un enlace que empiece con https://")
    return v


UrlImagen = Annotated[str, AfterValidator(_url_imagen)]

# Parejas de letra que se cargan en el frontend. Solo se aceptan estas para no
# depender de fuentes arbitrarias que el navegador no tenga.
FUENTES = {
    "clasica": {"display": "Instrument Serif", "texto": "Figtree"},
    "moderna": {"display": "Bricolage Grotesque", "texto": "Figtree"},
    "rustica": {"display": "Fraunces", "texto": "Work Sans"},
    "minimal": {"display": "Figtree", "texto": "Figtree"},
    "elegante": {"display": "Fraunces", "texto": "Figtree"},
    "urbana": {"display": "Bricolage Grotesque", "texto": "Work Sans"},
    "editorial": {"display": "Instrument Serif", "texto": "Work Sans"},
    "tecnica": {"display": "IBM Plex Mono", "texto": "Figtree"},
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
    """Paleta libre: el dueño escoge cualquier color. El panel avisa si algo no se lee
    bien (WCAG AA), pero ya no lo bloquea; es su marca."""

    fondo: str = "#F4EDE1"
    superficie: str = "#FFFBF4"
    tinta: str = "#1C1A17"
    acento: str = "#C03C14"
    sobre_acento: str = "#FFF6EE"
    # Opcionales: si van vacíos se derivan de los de arriba.
    precio: str | None = None
    titulos: str | None = None
    secundario: str | None = None
    borde: str | None = None

    @field_validator("*")
    @classmethod
    def _hex(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if not HEX.match(v):
            raise ValueError("Usa un color en formato #RRGGBB")
        return v.upper()

    def avisos(self) -> list[str]:
        av = []
        if contraste(self.tinta, self.fondo) < 4.5 or contraste(self.tinta, self.superficie) < 4.5:
            av.append("El texto no se lee bien sobre el fondo o las tarjetas")
        if contraste(self.sobre_acento, self.acento) < 4.5:
            av.append("El texto de los botones no se lee bien sobre el acento")
        return av


class Fondo(BaseModel):
    imagen_url: UrlImagen | None = None
    # Capa del color de fondo encima de la imagen, para que el texto se siga leyendo.
    velo: int = Field(default=70, ge=0, le=100)
    desenfoque: int = Field(default=0, ge=0, le=24)
    fijo: bool = True  # la imagen se queda quieta al hacer scroll
    degradado: bool = False  # degradado suave entre el fondo y el acento
    patron: Literal["ninguno", "puntos", "lineas", "cuadricula", "papel"] = "ninguno"


class Animaciones(BaseModel):
    entrada: Literal["ninguna", "suave", "deslizar", "escala", "rebote", "cascada"] = "suave"
    velocidad: Literal["lenta", "normal", "rapida"] = "normal"
    tarjetas: Literal["ninguna", "elevar", "brillo", "inclinar"] = "elevar"
    boton_carrito: Literal["ninguna", "pulso", "brillo", "flotar"] = "ninguna"
    fondo: Literal["ninguna", "degradado_vivo", "burbujas", "destellos"] = "ninguna"
    celebrar_pago: Literal["ninguna", "confeti", "chispas", "emoji"] = "confeti"
    emoji_celebracion: str = Field(default="🎉", max_length=8)


class Diseno(BaseModel):
    tarjetas: Literal["lista", "cuadricula", "grande", "compacta"] = "lista"
    foto_forma: Literal["cuadrada", "redonda", "ancha"] = "cuadrada"
    foto_lado: Literal["izquierda", "derecha"] = "izquierda"
    densidad: Literal["compacta", "normal", "amplia"] = "normal"
    sombra: Literal["ninguna", "suave", "marcada"] = "suave"
    borde: bool = True
    tamano_texto: int = Field(default=100, ge=85, le=130)
    alinear_titulos: Literal["izquierda", "centro"] = "izquierda"
    mayusculas_titulos: bool = False
    categorias: Literal["chips", "subrayado", "pastillas"] = "chips"
    mostrar_descripciones: bool = True


class Textos(BaseModel):
    saludo: str = Field(default="¿Qué se les antoja?", max_length=60)
    subtitulo: str = Field(default="Todo lo que pidan cae en la cuenta de la mesa.", max_length=120)
    palabra_mesa: str = Field(default="Mesa", max_length=20)
    gracias: str = Field(default="¡Gracias por venir!", max_length=80)


class Marca(BaseModel):
    giro: Literal[GIROS] = "restaurante"  # type: ignore[valid-type]
    colores: Colores = Colores()
    fuentes: Literal[tuple(FUENTES)] = "clasica"  # type: ignore[valid-type]
    logo_url: UrlImagen | None = None
    portada_url: UrlImagen | None = None
    radio: Literal["suave", "redondo", "recto", "pildora"] = "redondo"
    fondo: Fondo = Fondo()
    animaciones: Animaciones = Animaciones()
    diseno: Diseno = Diseno()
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
        datos["avisos"] = self.colores.avisos()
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

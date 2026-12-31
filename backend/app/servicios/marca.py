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
# Sin comillas, paréntesis ni diagonales invertidas: la dirección termina dentro de url("…") en CSS.
_URL_IMAGEN = re.compile(r"^(https://[^\s\"'()\\<>]{1,2000}|/api/imagenes/[0-9a-f-]{36})$")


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

# Letras que también se pueden elegir sueltas. Las de adorno solo sirven para títulos.
SOLO_TITULOS = ("Instrument Serif", "Bricolage Grotesque", "Fraunces", "Pacifico", "Bebas Neue", "Abril Fatface", "Righteous", "Permanent Marker", "Caveat", "Playfair Display", "Cinzel")
PARA_LEER = ("Figtree", "Work Sans", "IBM Plex Mono", "Nunito", "Lora")
FAMILIAS = SOLO_TITULOS + PARA_LEER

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
    degradado_forma: Literal["diagonal", "radial", "amanecer"] = "diagonal"
    patron: Literal["ninguno", "puntos", "lineas", "cuadricula", "papel", "mantel", "azulejo", "ondas", "zigzag", "rombos", "ladrillos", "rayas", "confeti"] = "ninguno"
    patron_color: Literal["tinta", "acento", "secundario"] = "tinta"
    patron_fuerza: int = Field(default=50, ge=10, le=100)
    patron_tamano: int = Field(default=100, ge=50, le=300)


class MarcaAgua(BaseModel):
    """Va detrás del contenido y tenue: identifica al restaurante sin estorbar para leer ni para escanear."""

    tipo: Literal["ninguna", "logo", "texto", "imagen"] = "ninguna"
    imagen_url: UrlImagen | None = None
    texto: str = Field(default="", max_length=40)
    acomodo: Literal["mosaico", "centro", "esquina"] = "mosaico"
    opacidad: int = Field(default=8, ge=2, le=25)
    tamano: int = Field(default=110, ge=40, le=320)
    giro: int = Field(default=-18, ge=-90, le=90)


class Letra(BaseModel):
    """Vacío: la de la pareja elegida en `fuentes`."""

    titulos: Literal[FAMILIAS] | None = None  # type: ignore[valid-type]
    texto: Literal[PARA_LEER] | None = None  # type: ignore[valid-type]
    tamano_titulos: int = Field(default=100, ge=70, le=150)
    espacio_titulos: int = Field(default=-1, ge=-5, le=20)  # centésimas de em


class Estilo(BaseModel):
    """Detalles que solo cambian cómo se ve. Cada uno se vuelve una clase «e-clave-valor» en la pantalla
    del comensal (frontend/src/ui/esencia.css). El primer valor es como se veía antes de existir."""

    encabezado: Literal["sencillo", "banda", "marco", "tarjeta"] = "sencillo"
    logo_forma: Literal["libre", "circulo", "cuadro", "placa"] = "libre"
    logo_tamano: Literal["medio", "chico", "grande", "enorme"] = "medio"
    titulo_adorno: Literal["ninguno", "linea", "onda", "puntos", "rombos", "marcador", "cinta"] = "ninguno"
    tarjeta: Literal["solida", "cristal", "contorno", "relieve", "nota", "sin_fondo"] = "solida"
    foto_marco: Literal["ninguno", "linea", "doble", "polaroid", "desfasado"] = "ninguno"
    foto_filtro: Literal["ninguno", "calido", "vivo", "suave", "sepia", "blanco_negro"] = "ninguno"
    foto_gesto: Literal["ninguno", "acercar", "girar", "respirar"] = "ninguno"
    precio: Literal["sencillo", "etiqueta", "sello", "subrayado"] = "sencillo"
    boton_forma: Literal["auto", "pildora", "recto", "cortado", "hoja"] = "auto"
    boton_estilo: Literal["hundible", "plano", "relieve", "degradado", "brillante"] = "hundible"
    boton_mas: Literal["circulo", "cuadro", "gota", "rombo"] = "circulo"
    campo: Literal["caja", "linea", "relleno"] = "caja"
    ventana: Literal["hoja", "centrada", "flotante", "completa", "boleto"] = "hoja"
    ventana_entrada: Literal["subir", "crecer", "desvanecer", "voltear", "caer"] = "subir"
    ventana_fondo: Literal["oscuro", "desenfocado", "color"] = "oscuro"
    avisos: Literal["oscuro", "color", "claro"] = "oscuro"
    bienvenida: Literal["ninguna", "logo", "cortina", "circulo", "persiana"] = "ninguna"
    transicion: Literal["ninguna", "desvanecer", "deslizar", "subir", "acercar"] = "ninguna"
    carga: Literal["circulo", "puntos", "barra", "logo", "vapor", "plato"] = "circulo"
    silueta: Literal["brillo", "latido", "ola"] = "brillo"


class Animaciones(BaseModel):
    entrada: Literal["ninguna", "suave", "deslizar", "escala", "rebote", "cascada", "enfocar", "girar", "abrir"] = "suave"
    velocidad: Literal["lenta", "normal", "rapida"] = "normal"
    tarjetas: Literal["ninguna", "elevar", "brillo", "inclinar", "latir", "marcar"] = "elevar"
    boton_carrito: Literal["ninguna", "pulso", "brillo", "flotar"] = "ninguna"
    fondo: Literal["ninguna", "degradado_vivo", "burbujas", "destellos", "vapor", "petalos", "emoji"] = "ninguna"
    celebrar_pago: Literal["ninguna", "confeti", "chispas", "emoji", "globos", "logo"] = "confeti"
    emoji_fondo: str = Field(default="🌶️", max_length=8)
    emoji_celebracion: str = Field(default="🎉", max_length=8)


class Diseno(BaseModel):
    tarjetas: Literal["lista", "cuadricula", "grande", "compacta"] = "lista"
    foto_forma: Literal["cuadrada", "redonda", "ancha", "arco", "hoja", "gota", "hexagono", "boleto", "nube"] = "cuadrada"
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
    carrito: str = Field(default="Ver carrito de la mesa", min_length=1, max_length=30)
    agregar: str = Field(default="Agregar", min_length=1, max_length=20)
    pie: str = Field(default="", max_length=160)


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
    estilo: Estilo = Estilo()
    letra: Letra = Letra()
    marca_agua: MarcaAgua = MarcaAgua()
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
        par = FUENTES[self.fuentes]
        datos["familias"] = {"display": self.letra.titulos or par["display"], "texto": self.letra.texto or par["texto"]}
        datos["avisos"] = self.colores.avisos()
        return datos


class Impresion(BaseModel):
    """Cómo se imprime en la impresora térmica (ESC/POS) desde la tableta del negocio."""

    ancho_mm: Literal[58, 80] = 80
    comanda_automatica: bool = True
    copias_comanda: int = Field(default=1, ge=1, le=3)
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

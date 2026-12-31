"""Quién responde por los datos personales. La ley pide su nombre y domicilio en el aviso."""

from __future__ import annotations

import re
from typing import Annotated, Any

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.config import Config


def _contacto(valor: str) -> str:
    if re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", valor) or re.fullmatch(r"\+?[\d\s()-]{10,20}", valor):
        return valor
    raise ValueError("Escribe un correo o un teléfono de 10 dígitos")


class Responsable(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    nombre: str = Field(min_length=3, max_length=160)
    domicilio: str = Field(min_length=10, max_length=300)
    contacto: Annotated[str, Field(max_length=120), AfterValidator(_contacto)]


def responsable_de(guardado: dict[str, Any]) -> dict | None:
    return Responsable.model_validate(guardado).model_dump() if guardado else None


def plataforma(cfg: Config) -> dict | None:
    """Quien opera este servidor. A medias no se muestra: un aviso sin domicilio no cumple."""
    datos = {"nombre": cfg.privacidad_responsable, "domicilio": cfg.privacidad_domicilio, "contacto": cfg.privacidad_contacto}
    return datos if all(datos.values()) else None

"""Configuración desde variables de entorno (nunca llaves en el código)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _url_async(url: str) -> str:
    # Render da postgres://...; SQLAlchemy async necesita postgresql+asyncpg://
    for prefijo in ("postgres://", "postgresql://"):
        if url.startswith(prefijo):
            return "postgresql+asyncpg://" + url[len(prefijo):]
    return url


@dataclass(frozen=True)
class Config:
    database_url: str = field(default_factory=lambda: _url_async(os.environ.get("DATABASE_URL", "")))
    secret_key: str = field(default_factory=lambda: os.environ.get("SECRET_KEY", ""))
    cookies_seguras: bool = field(default_factory=lambda: os.environ.get("COOKIES_SEGURAS", "1") == "1")
    duracion_sesion_staff_h: int = field(default_factory=lambda: int(os.environ.get("DURACION_SESION_STAFF_H", "12")))

    def validar(self) -> None:
        if not self.database_url:
            raise RuntimeError("Falta DATABASE_URL")
        if len(self.secret_key) < 32:
            raise RuntimeError("SECRET_KEY debe tener al menos 32 caracteres")


def cargar() -> Config:
    return Config()

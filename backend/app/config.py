"""Configuración desde variables de entorno (nunca llaves en el código)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from app.cifrado import Cifrador


def _url_async(url: str) -> str:
    # Render da postgres://...; SQLAlchemy async necesita postgresql+asyncpg://
    for prefijo in ("postgres://", "postgresql://"):
        if url.startswith(prefijo):
            return "postgresql+asyncpg://" + url[len(prefijo):]
    return url


@dataclass(frozen=True)
class Config:
    database_url: str = field(default_factory=lambda: _url_async(os.environ.get("DATABASE_URL", "")))
    db_schema: str = field(default_factory=lambda: os.environ.get("DB_SCHEMA", ""))
    secret_key: str = field(default_factory=lambda: os.environ.get("SECRET_KEY", ""))
    cookies_seguras: bool = field(default_factory=lambda: os.environ.get("COOKIES_SEGURAS", "1") == "1")
    duracion_sesion_staff_h: int = field(default_factory=lambda: int(os.environ.get("DURACION_SESION_STAFF_H", "12")))
    # Una o varias llaves separadas por comas: la primera cifra y todas descifran (ver recifrar.py).
    fernet_key: str = field(default_factory=lambda: os.environ.get("FERNET_KEYS") or os.environ.get("FERNET_KEY", ""))
    pey_modo: str = field(default_factory=lambda: os.environ.get("PEY_MODO", "live"))  # live | simulado
    pey_base_url: str = field(default_factory=lambda: os.environ.get("PEY_BASE_URL", "https://api.pey.mx"))
    # Conciliación con pey cada N segundos (0 la apaga; las pruebas llaman barrer() directo).
    barrido_s: int = field(default_factory=lambda: int(os.environ.get("BARRIDO_S", "60")))
    # Carpeta con el frontend compilado; vacía = solo API (desarrollo con vite).
    frontend_dir: str = field(default_factory=lambda: os.environ.get("FRONTEND_DIR", ""))
    # Cabecera donde el proxy pone la IP del visitante (CF-Connecting-IP detrás de Cloudflare). Solo si
    # toda petición pasa por ese proxy: si no, cualquiera la escribe. Vacía = la IP de la conexión.
    cabecera_ip: str = field(default_factory=lambda: os.environ.get("CABECERA_IP", ""))
    # "avisos": Postgres despierta a las pantallas (LISTEN/NOTIFY). "sondeo": preguntan cada segundo;
    # hace falta si la conexión pasa por un pooler que no conserva la sesión, como pgbouncer.
    tiempo_real: str = field(default_factory=lambda: os.environ.get("TIEMPO_REAL", "avisos"))
    # Quien opera este servidor, para el aviso de privacidad de las cuentas del personal.
    privacidad_responsable: str = field(default_factory=lambda: os.environ.get("PRIVACIDAD_RESPONSABLE", "").strip())
    privacidad_domicilio: str = field(default_factory=lambda: os.environ.get("PRIVACIDAD_DOMICILIO", "").strip())
    privacidad_contacto: str = field(default_factory=lambda: os.environ.get("PRIVACIDAD_CONTACTO", "").strip())
    # "json": una línea por suceso, para un servidor. "texto": para leerlo en la terminal.
    registros: str = field(default_factory=lambda: os.environ.get("REGISTROS", "texto"))

    def validar(self) -> None:
        if not self.database_url:
            raise RuntimeError("Falta DATABASE_URL")
        if len(self.secret_key) < 32:
            raise RuntimeError("SECRET_KEY debe tener al menos 32 caracteres")
        if self.db_schema and not self.db_schema.replace("_", "").isalnum():
            raise RuntimeError("DB_SCHEMA solo admite letras, números y _")
        if self.registros not in ("json", "texto"):
            raise RuntimeError("REGISTROS debe ser json o texto")
        if self.pey_modo not in ("live", "simulado"):
            raise RuntimeError("PEY_MODO debe ser live o simulado")
        if self.pey_modo == "live" and not self.fernet_key:
            raise RuntimeError("Falta FERNET_KEY para guardar las llaves de pey cifradas")
        try:
            Cifrador(self.fernet_key)
        except ValueError:
            raise RuntimeError("FERNET_KEYS tiene una llave que no es válida") from None


def cargar() -> Config:
    return Config()

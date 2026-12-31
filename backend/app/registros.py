"""Registros en JSON, una línea por suceso, con el id de la petición que lo causó.

No llevan datos de las personas. La dirección se guarda como plantilla (`/api/mesas/{qr_token}`)
porque el token de la mesa va en ella, y de un error se guarda el tipo y el lugar, no su mensaje: los
de la base y los de validación repiten lo que alguien escribió.
"""

from __future__ import annotations

import json
import logging
import secrets
import sys
import time
import traceback
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

from starlette.datastructures import MutableHeaders

peticion_actual: ContextVar[str | None] = ContextVar("peticion_actual", default=None)
log = logging.getLogger("cuentas.peticiones")
SIN_RUIDO = ("/api/salud", "/api/salud/listo")
CON_MENSAJE = (OSError, RuntimeError)  # hablan del servidor, no de lo que mandó alguien


def _error(e: BaseException) -> dict[str, Any]:
    lugares = [f"{m.filename.split('/backend/')[-1].split('site-packages/')[-1]}:{m.lineno} {m.name}" for m in traceback.extract_tb(e.__traceback__)]
    datos: dict[str, Any] = {"tipo": type(e).__name__, "donde": lugares[-8:]}
    if codigo := getattr(getattr(e, "orig", None), "sqlstate", None):
        datos["sqlstate"] = codigo
    if type(e).__module__ == "builtins" and isinstance(e, CON_MENSAJE):
        datos["mensaje"] = str(e)[:200]
    return datos


def _campos(record: logging.LogRecord) -> dict[str, Any]:
    campos: dict[str, Any] = {"evento": getattr(record, "evento", "registro")}
    if peticion := peticion_actual.get():
        campos["peticion"] = peticion
    campos |= getattr(record, "datos", {})
    if record.exc_info and record.exc_info[1]:
        campos["error"] = _error(record.exc_info[1])
    return campos


class FormatoJson(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        en = datetime.fromtimestamp(record.created, timezone.utc).isoformat(timespec="milliseconds")
        base = {"en": en, "nivel": record.levelname, "de": record.name, "mensaje": record.getMessage()}
        return json.dumps(base | _campos(record), ensure_ascii=False, default=str)


class FormatoTexto(logging.Formatter):
    """Para leerlo en la terminal: mismo contenido y, en un error, la traza completa."""

    def format(self, record: logging.LogRecord) -> str:
        datos = " ".join(f"{k}={v}" for k, v in getattr(record, "datos", {}).items())
        linea = f"{record.levelname:<7} {record.name}: {record.getMessage()} {datos}".rstrip()
        return f"{linea}\n{self.formatException(record.exc_info)}" if record.exc_info else linea


def suceso(registro: logging.Logger, nivel: int, evento: str, mensaje: str, *, error: BaseException | None = None, **datos: Any) -> None:
    registro.log(nivel, mensaje, extra={"evento": evento, "datos": datos}, exc_info=error)


def iniciar(formato: str) -> None:
    """Todo sale por la misma salida. Sustituye la línea de acceso de uvicorn, que copia la dirección completa."""
    salida = logging.StreamHandler(sys.stdout)
    salida.setFormatter(FormatoJson() if formato == "json" else FormatoTexto())
    for nombre in ("cuentas", "uvicorn"):
        registro = logging.getLogger(nombre)
        registro.handlers, registro.propagate = [salida], False
        registro.setLevel(logging.INFO)
    logging.getLogger("uvicorn.error").handlers = []
    logging.getLogger("uvicorn.error").propagate = True
    # Ya lo registró `Peticiones`, con el id de la petición.
    logging.getLogger("uvicorn.error").addFilter(lambda r: "Exception in ASGI application" not in r.getMessage())
    acceso = logging.getLogger("uvicorn.access")
    acceso.handlers, acceso.propagate = [], False


class Peticiones:
    """Le pone id a cada petición, lo devuelve en X-Request-Id y registra cómo terminó."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ident, inicio, estado = secrets.token_hex(8), time.perf_counter(), 0
        marca = peticion_actual.set(ident)

        async def enviar(mensaje):
            nonlocal estado
            if mensaje["type"] == "http.response.start":
                estado = mensaje["status"]
                MutableHeaders(scope=mensaje)["X-Request-Id"] = ident
            await send(mensaje)

        try:
            await self.app(scope, receive, enviar)
        except Exception as e:
            estado = 500
            suceso(log, logging.ERROR, "error", "la petición falló", error=e)
            raise
        finally:
            if scope["path"] not in SIN_RUIDO or estado >= 400:
                ruta = getattr(scope.get("route"), "path", None) or "(desconocida)"
                suceso(log, logging.INFO, "peticion", f"{scope['method']} {ruta} {estado}", metodo=scope["method"], ruta=ruta, estado=estado,
                       ms=round((time.perf_counter() - inicio) * 1000))
            peticion_actual.reset(marca)

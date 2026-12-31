"""Leer el cuerpo de una petición sin aceptar más de lo permitido."""

from __future__ import annotations

from fastapi import HTTPException, Request


async def leer(request: Request, maximo: int, mensaje: str = "La petición es demasiado grande") -> bytes:
    """Corta en cuanto se pasa del tope. Content-Length solo adelanta el rechazo: puede faltar o mentir."""
    declarado = request.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > maximo:
        raise HTTPException(413, mensaje)
    datos = bytearray()
    async for trozo in request.stream():
        datos += trozo
        if len(datos) > maximo:
            raise HTTPException(413, mensaje)
    return bytes(datos)

"""Cabeceras de seguridad para todas las respuestas.

Es un middleware ASGI directo porque BaseHTTPMiddleware se atraviesa en los streams SSE. No hay CORS
a propósito: el navegador recibe el sitio y la API del mismo origen, y ningún otro sitio la necesita.
"""

from __future__ import annotations

from starlette.datastructures import MutableHeaders

# Las fotos del menú pueden venir de otros sitios (https) y la marca se aplica con estilos en línea.
CSP = "; ".join((
    "default-src 'self'",
    "img-src 'self' data: blob: https:",
    "style-src 'self' 'unsafe-inline'",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    "frame-ancestors 'none'",
))


class Cabeceras:
    def __init__(self, app, https: bool):
        self.app = app
        self.fijas = {
            "Content-Security-Policy": CSP,
            # El token del QR va en la dirección: que no salga hacia otros sitios.
            "Referrer-Policy": "same-origin",
            "X-Content-Type-Options": "nosniff",
        }
        if https:
            self.fijas["Strict-Transport-Security"] = "max-age=31536000"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def enviar(mensaje):
            if mensaje["type"] == "http.response.start":
                headers = MutableHeaders(scope=mensaje)
                for nombre, valor in self.fijas.items():
                    headers.setdefault(nombre, valor)
            await send(mensaje)

        await self.app(scope, receive, enviar)

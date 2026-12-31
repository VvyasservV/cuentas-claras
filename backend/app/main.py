from __future__ import annotations

import asyncio
import mimetypes
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text

from app import config as cfg_mod, db, registros
from app.cabeceras import Cabeceras
from app.rutas import auth, cliente, cocina, desarrollo, imagenes, mesero, panel, personal, privacidad, webhooks
from app.servicios import conciliacion, tiempo_real, vigilancia
from app.servicios.cobros import fabrica_pey
from app.servicios.sesiones import ErrorSesion


def crear_app(config: cfg_mod.Config | None = None) -> FastAPI:
    config = config or cfg_mod.cargar()
    config.validar()

    @asynccontextmanager
    async def vida(app: FastAPI):
        registros.iniciar(config.registros)
        db.iniciar(config.database_url, config.db_schema)
        fondo = [asyncio.create_task(tiempo_real.ciclo_limpieza(db.fabrica)), asyncio.create_task(vigilancia.ciclo(db.fabrica))]
        if config.barrido_s > 0:
            fondo.append(asyncio.create_task(conciliacion.ciclo_barrido(db.fabrica, app.state.pey_de, config.barrido_s, app.state.pulso)))
        if config.tiempo_real != "sondeo":
            fondo.append(asyncio.create_task(tiempo_real.escuchar_avisos(db.conexion_avisos)))
        yield
        for tarea in fondo:
            tarea.cancel()
        await asyncio.gather(*fondo, return_exceptions=True)
        await db.cerrar()

    # La documentación de la API solo se sirve en desarrollo (sin https).
    docs = {} if not config.cookies_seguras else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="Cuentas Claras", lifespan=vida, **docs)
    app.add_middleware(Cabeceras, https=config.cookies_seguras)
    app.add_middleware(registros.Peticiones)  # el último en agregarse es el de afuera
    app.state.config = config
    app.state.pulso = vigilancia.Pulso(config.barrido_s)
    app.state.pey_de = fabrica_pey(config)  # las pruebas lo cambian por un pey falso

    @app.exception_handler(ErrorSesion)
    async def _error_sesion(_: Request, e: ErrorSesion):
        return JSONResponse({"detail": e.mensaje}, status_code=e.codigo)

    @app.get("/api/salud")
    async def salud():
        """¿El servidor está vivo? Lo usa la plataforma para reiniciarlo."""
        async with db.fabrica()() as s:
            await s.execute(text("select 1"))
        return {"ok": True}

    @app.get("/api/salud/listo")
    async def salud_listo(request: Request):
        """¿Está haciendo su trabajo? Para una alerta: reiniciar no siempre lo arregla."""
        estado = await vigilancia.listo(db.fabrica(), request.app.state.pulso)
        return JSONResponse(estado, status_code=200 if estado["listo"] else 503)

    app.include_router(auth.router)
    app.include_router(cliente.router)
    app.include_router(mesero.router)
    app.include_router(cocina.router)
    app.include_router(panel.router)
    app.include_router(personal.router)
    app.include_router(webhooks.router)
    app.include_router(imagenes.router)
    app.include_router(privacidad.router)
    if config.pey_modo == "simulado":
        app.include_router(desarrollo.router)
    _servir_frontend(app, config.frontend_dir)
    return app


def _servir_frontend(app: FastAPI, carpeta: str) -> None:
    """En producción el mismo contenedor sirve el frontend ya compilado (un solo servicio)."""
    raiz = Path(carpeta).resolve() if carpeta else None
    if not raiz or not (raiz / "index.html").is_file():
        return
    indice = raiz / "index.html"

    @app.get("/{ruta:path}", include_in_schema=False)
    async def spa(ruta: str, request: Request):
        if ruta.startswith("api/"):
            raise HTTPException(404)
        archivo = (raiz / ruta).resolve()
        if ruta and archivo.is_file() and archivo.is_relative_to(raiz):
            cache = "public, max-age=31536000, immutable" if ruta.startswith("assets/") else "no-cache"
            cabeceras = {"Cache-Control": cache}
            # vite.config.ts deja una copia .gz junto a cada archivo de texto.
            comprimido = archivo.with_name(archivo.name + ".gz")
            if comprimido.is_file():
                cabeceras["Vary"] = "Accept-Encoding"
                if "gzip" in request.headers.get("accept-encoding", ""):
                    tipo = mimetypes.guess_type(archivo.name)[0] or "application/octet-stream"
                    return FileResponse(comprimido, media_type=tipo, headers={**cabeceras, "Content-Encoding": "gzip"})
            return FileResponse(archivo, headers=cabeceras)
        # Rutas del frontend (/mesa/..., /negocio/...) las resuelve React.
        return FileResponse(indice, headers={"Cache-Control": "no-cache"})

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import config as cfg_mod, db
from app.rutas import auth, cliente, cocina, mesero, panel, webhooks
from app.servicios import conciliacion
from app.servicios.cobros import fabrica_pey
from app.servicios.sesiones import ErrorSesion


def crear_app(config: cfg_mod.Config | None = None) -> FastAPI:
    config = config or cfg_mod.cargar()
    config.validar()

    @asynccontextmanager
    async def vida(app: FastAPI):
        db.iniciar(config.database_url)
        barrido = asyncio.create_task(conciliacion.ciclo_barrido(db.fabrica, app.state.pey_de, config.barrido_s)) if config.barrido_s > 0 else None
        yield
        if barrido:
            barrido.cancel()
            with suppress(asyncio.CancelledError):
                await barrido
        await db.cerrar()

    app = FastAPI(title="Cuentas Claras", lifespan=vida)
    app.state.config = config
    app.state.pey_de = fabrica_pey(config)  # las pruebas lo cambian por un pey falso

    @app.exception_handler(ErrorSesion)
    async def _error_sesion(_: Request, e: ErrorSesion):
        return JSONResponse({"detail": e.mensaje}, status_code=e.codigo)

    @app.get("/api/salud")
    async def salud():
        async with db.fabrica()() as s:
            await s.execute(text("select 1"))
        return {"ok": True}

    app.include_router(auth.router)
    app.include_router(cliente.router)
    app.include_router(mesero.router)
    app.include_router(cocina.router)
    app.include_router(panel.router)
    app.include_router(webhooks.router)
    return app

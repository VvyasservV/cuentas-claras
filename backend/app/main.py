from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app import config as cfg_mod, db
from app.rutas import auth, cliente, cocina, mesero, panel
from app.servicios.cobros import fabrica_pey
from app.servicios.sesiones import ErrorSesion


def crear_app(config: cfg_mod.Config | None = None) -> FastAPI:
    config = config or cfg_mod.cargar()
    config.validar()

    @asynccontextmanager
    async def vida(app: FastAPI):
        db.iniciar(config.database_url)
        yield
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
    return app

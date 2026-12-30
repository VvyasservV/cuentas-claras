"""Las pantallas del personal no deben retener conexiones mientras escuchan eventos."""

import asyncio
import contextlib
import socket

import httpx
import pytest
import uvicorn
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

PANTALLAS = 16  # una más que el pool por omisión: 5 fijas y 10 extra


@contextlib.asynccontextmanager
async def servidor(app):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen(128)
        # El fixture `app` ya inició la base; sin lifespan no arranca el barrido de pagos.
        srv = uvicorn.Server(uvicorn.Config(app, lifespan="off", log_level="error", timeout_graceful_shutdown=1))
        tarea = asyncio.create_task(srv.serve(sockets=[s]))
        try:
            yield f"http://127.0.0.1:{s.getsockname()[1]}"
        finally:
            srv.should_exit = True
            await tarea


async def retenidas(url) -> int:
    """Conexiones con una transacción abierta y sin uso desde hace medio segundo."""
    motor = create_async_engine(url, poolclass=NullPool)  # fuera del pool que se mide
    async with motor.connect() as c:
        return await c.scalar(text(
            "select count(*) from pg_stat_activity where datname = current_database() "
            "and state = 'idle in transaction' and state_change < clock_timestamp() - interval '500 ms'"
        ))


async def escuchar(c, ruta, abierta):
    async with c.stream("GET", ruta) as r:
        if r.status_code == 200:
            abierta.set()
            async for _ in r.aiter_raw():
                pass


async def medir(app, url, ruta, correo, clave, pantallas):
    async with servidor(app) as base:
        limites = httpx.Limits(max_connections=None)
        async with httpx.AsyncClient(base_url=base, timeout=httpx.Timeout(5, read=None), limits=limites) as c:
            assert (await c.post("/api/auth/login", json={"email": correo, "password": clave})).status_code == 200
            await asyncio.sleep(0.7)
            antes = await retenidas(url)
            abiertas = [asyncio.Event() for _ in range(pantallas)]
            tareas = [asyncio.create_task(escuchar(c, ruta, a)) for a in abiertas]
            try:
                with contextlib.suppress(TimeoutError):
                    async with asyncio.timeout(5):
                        await asyncio.gather(*(a.wait() for a in abiertas))
                await asyncio.sleep(1.2)
                durante = await retenidas(url)
                try:
                    salud = (await c.get("/api/salud", timeout=3)).status_code
                except httpx.TimeoutException:
                    salud = None
            finally:
                for t in tareas:
                    t.cancel()
                await asyncio.gather(*tareas, return_exceptions=True)
            await asyncio.sleep(2.5)  # el stream nota el cierre en su siguiente vuelta
            return {"abiertas": sum(a.is_set() for a in abiertas), "antes": antes, "durante": durante, "despues": await retenidas(url), "salud": salud}


@pytest.mark.parametrize("ruta, correo, clave", [
    ("/api/cocina/eventos", "cocina@prueba.local", "clave-cocina"),
    ("/api/mesero/eventos", "mesero@prueba.local", "clave-mesero"),
])
async def test_las_pantallas_abiertas_no_retienen_conexiones(app, datos, cfg, ruta, correo, clave):
    m = await medir(app, cfg.database_url, ruta, correo, clave, PANTALLAS)
    assert m == {"abiertas": PANTALLAS, "antes": 0, "durante": 0, "despues": 0, "salud": 200}

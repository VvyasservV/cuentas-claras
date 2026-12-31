from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import NullPool


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_fabrica: async_sessionmaker[AsyncSession] | None = None


def iniciar(url: str, esquema: str = "") -> None:
    global _engine, _fabrica
    # Red de seguridad: si algún código olvida cerrar una transacción, Postgres la corta en un minuto
    # en vez de dejar apartada la conexión. Ninguna operación espera a pey con una transacción abierta.
    ajustes = {"idle_in_transaction_session_timeout": "60000"}
    if esquema:  # la app vive en su propio esquema (p. ej. si comparte instancia de Postgres)
        ajustes["search_path"] = esquema
    _engine = create_async_engine(url, pool_pre_ping=True, hide_parameters=True, connect_args={"server_settings": ajustes})
    _fabrica = async_sessionmaker(_engine, expire_on_commit=False)


def motor() -> AsyncEngine:
    if _engine is None:
        raise RuntimeError("La base de datos no está iniciada")
    return _engine


@asynccontextmanager
async def conexion_avisos():
    """Conexión de asyncpg fuera del pool, para escuchar NOTIFY todo el tiempo."""
    aparte = create_async_engine(motor().url, poolclass=NullPool, isolation_level="AUTOCOMMIT")
    conexion = await aparte.connect()
    try:
        yield (await conexion.get_raw_connection()).driver_connection
    finally:
        with suppress(Exception):  # si ya estaba caída no hay nada que cerrar
            await conexion.close()
        await aparte.dispose()


async def cerrar() -> None:
    if _engine is not None:
        await _engine.dispose()


def fabrica() -> async_sessionmaker[AsyncSession]:
    if _fabrica is None:
        raise RuntimeError("La base de datos no está iniciada")
    return _fabrica


async def sesion_db() -> AsyncIterator[AsyncSession]:
    async with fabrica()() as s:
        yield s

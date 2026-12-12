from __future__ import annotations

from collections.abc import AsyncIterator

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    pass


_engine: AsyncEngine | None = None
_fabrica: async_sessionmaker[AsyncSession] | None = None


def iniciar(url: str) -> None:
    global _engine, _fabrica
    _engine = create_async_engine(url, pool_pre_ping=True)
    _fabrica = async_sessionmaker(_engine, expire_on_commit=False)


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

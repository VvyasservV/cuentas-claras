"""Migraciones con conexión síncrona (psycopg); la app usa asyncpg."""

import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool, text

from app import modelos  # noqa: F401  registra las tablas
from app.db import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _url() -> str:
    url = os.environ.get("DATABASE_URL", "")
    if not url:
        raise RuntimeError("Falta DATABASE_URL")
    for prefijo in ("postgres://", "postgresql://", "postgresql+asyncpg://"):
        if url.startswith(prefijo):
            return "postgresql+psycopg://" + url[len(prefijo):]
    return url


ESQUEMA = os.environ.get("DB_SCHEMA", "")
if ESQUEMA and not ESQUEMA.replace("_", "").isalnum():
    raise RuntimeError("DB_SCHEMA solo admite letras, números y _")


# Un solo servidor migra a la vez; los demás esperan y no encuentran nada pendiente.
CANDADO = 7_240_112
# Columnas que el código ya no usa. Se borran en la versión siguiente, cuando ya no quede corriendo
# ninguna que las lea (docs/decisiones/0006).
POR_BORRAR = {("restaurante", "modo_cocina")}


def _comparar(objeto, nombre, tipo, reflejado, _) -> bool:
    return not (tipo == "column" and reflejado and (objeto.table.name, nombre) in POR_BORRAR)


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=Base.metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    opciones = {"connect_args": {"options": f"-csearch_path={ESQUEMA}"}} if ESQUEMA else {}
    engine = create_engine(_url(), poolclass=pool.NullPool, **opciones)
    with engine.connect() as conexion:
        conexion.execute(text("SELECT pg_advisory_lock(:k)"), {"k": CANDADO})  # se suelta al cerrar la conexión
        if ESQUEMA:
            conexion.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{ESQUEMA}"'))
        conexion.commit()
        context.configure(connection=conexion, target_metadata=Base.metadata, compare_type=True, include_object=_comparar)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

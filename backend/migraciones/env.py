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


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=Base.metadata, literal_binds=True, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    opciones = {"connect_args": {"options": f"-csearch_path={ESQUEMA}"}} if ESQUEMA else {}
    engine = create_engine(_url(), poolclass=pool.NullPool, **opciones)
    if ESQUEMA:
        with engine.begin() as c:
            c.execute(text(f'CREATE SCHEMA IF NOT EXISTS "{ESQUEMA}"'))
    with engine.connect() as conexion:
        context.configure(connection=conexion, target_metadata=Base.metadata, compare_type=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

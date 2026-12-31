"""Límite de intentos guardado en Postgres, para que valga con varios procesos y tras reiniciar.

Cada intento se cuenta antes de revisarlo, en una sola instrucción: así doce intentos a la vez no
pasan como si fueran el primero. La clave va resumida con la llave del servidor; no se guardan
correos ni direcciones IP.
"""

from __future__ import annotations

import hashlib
import hmac
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import case, delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.modelos import LimiteIntentos
from app.servicios.sesiones import ErrorSesion

CONSERVAR = timedelta(days=1)


@dataclass(frozen=True)
class Limite:
    clave: str
    maximo: int
    ventana: timedelta


def limite(secret_key: str, nombre: str, quien: str, maximo: int, minutos: int) -> Limite:
    resumen = hmac.new(secret_key.encode(), f"{nombre}:{quien}".encode(), hashlib.sha256).hexdigest()
    return Limite(resumen, maximo, timedelta(minutes=minutos))


async def contar(db: AsyncSession, *limites: Limite) -> None:
    """Suma un intento a cada límite, lo guarda y avisa con 429 si alguno se pasó."""
    pasado = nueva = False
    for li in sorted(limites, key=lambda x: x.clave):  # siempre en el mismo orden: sin bloqueos cruzados
        vencida = LimiteIntentos.inicio < func.now() - li.ventana
        cuenta = await db.scalar(
            insert(LimiteIntentos)
            .values(clave=li.clave, inicio=func.now(), cuenta=1)
            .on_conflict_do_update(
                index_elements=[LimiteIntentos.clave],
                set_={
                    "cuenta": case((vencida, 1), else_=LimiteIntentos.cuenta + 1),
                    "inicio": case((vencida, func.now()), else_=LimiteIntentos.inicio),
                },
            )
            .returning(LimiteIntentos.cuenta)
        )
        pasado |= cuenta > li.maximo
        nueva |= cuenta == 1
    await db.commit()
    if nueva:
        await db.execute(_vencidos())
        await db.commit()
    if pasado:
        raise ErrorSesion("Demasiados intentos. Espera unos minutos y vuelve a probar.", 429)


def _vencidos():
    return delete(LimiteIntentos).where(LimiteIntentos.inicio < func.now() - CONSERVAR)


async def purgar(fabrica: async_sessionmaker[AsyncSession]) -> int:
    async with fabrica() as db:
        borrados = (await db.execute(_vencidos())).rowcount
        await db.commit()
        return borrados


async def olvidar(db: AsyncSession, *limites: Limite) -> None:
    """Tras un acierto. Quien llama confirma la transacción."""
    await db.execute(delete(LimiteIntentos).where(LimiteIntentos.clave.in_([li.clave for li in limites])))

"""Eventos para SSE.

La tabla `evento` es la fuente de verdad: se escribe en la misma transacción que el cambio, y cada
stream la lee desde el último id que entregó. Postgres además avisa con NOTIFY en cuanto se confirma,
así que nadie tiene que preguntar cada segundo si hubo algo nuevo.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator, Sequence
from contextlib import AbstractAsyncContextManager, contextmanager, suppress
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import delete, event, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Session

from app.modelos import Evento, Restaurante

log = logging.getLogger("cuentas.tiempo_real")

# La interfaz tiene la misma lista en frontend/src/eventos.ts: EventSource ignora los tipos que no
# conoce sin avisar. Una prueba compara las dos.
TIPOS = frozenset({
    "sesion.snapshot", "sesion.actualizada", "sesion.abierta", "sesion.cerrada", "sesion.reabierta", "sesion.pago", "sesion.cobro_pedido", "sesion.pagada",
    "ronda.nueva", "ronda.actualizada", "item.cancelado",
    "menu.disponibilidad", "menu.actualizado", "menu.marca",
})

INTERVALO_S = 1.0  # sondeo mientras no haya avisos de Postgres
RESPALDO_S = 30.0  # con avisos, por si alguno se perdiera
PING_CADA_S = 20.0
REVISAR_CADA_S = 15.0  # permiso de la pantalla, mientras no haya avisos
RETENCION = timedelta(hours=24)
PURGAR_CADA_S = 3600.0
CANAL_PG = "cuentas_evento"
_PENDIENTES = "eventos_pendientes"


def canal_sesion(sesion_id: uuid.UUID) -> str:
    return f"sesion:{sesion_id}"


def canal_piso(restaurante_id: uuid.UUID) -> str:
    return f"piso:{restaurante_id}"


def canal_cocina(restaurante_id: uuid.UUID) -> str:
    return f"cocina:{restaurante_id}"


def canal_menu(restaurante_id: uuid.UUID) -> str:
    return f"menu:{restaurante_id}"


# --- publicar --------------------------------------------------------------------------------------


def publicar(
    db: AsyncSession,
    restaurante_id: uuid.UUID,
    canal: str,
    tipo: str,
    payload: dict[str, Any],
    sesion_version: int | None = None,
) -> None:
    """Aparta el evento; se escribe al confirmar la transacción (ver `_escribir`)."""
    if tipo not in TIPOS:
        raise ValueError(f"Tipo de evento desconocido: {tipo}")
    if not db.in_transaction():
        db.sync_session.begin()  # así un rollback también descarta el evento
    db.info.setdefault(_PENDIENTES, []).append(
        Evento(restaurante_id=restaurante_id, canal=canal, tipo=tipo, payload=payload, sesion_version=sesion_version)
    )


@event.listens_for(Session, "before_commit")
def _escribir(session: Session) -> None:
    """Inserta los eventos con un turno por restaurante, para que ids y confirmaciones vayan en orden.

    El id se asigna al insertar. Sin turno, el 1 puede confirmarse después que el 2: quien ya leyó
    el 2 nunca pide el 1, y cocina se queda sin ver un pedido. El turno se toma al final de la
    transacción y dura solo lo que tarda en confirmarse. Antes se aparta la fila del restaurante que
    el evento referencia, para no esperarla con el turno en la mano.
    """
    if session.in_nested_transaction() or not session.info.get(_PENDIENTES):
        return
    session.flush()
    eventos = session.info.pop(_PENDIENTES)
    for r in sorted({e.restaurante_id for e in eventos}, key=str):
        session.execute(select(Restaurante.id).where(Restaurante.id == r).with_for_update(read=True, key_share=True))
        session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"evento:{r}", 0))))
    session.add_all(eventos)
    session.flush()
    for canal in sorted({e.canal for e in eventos}):
        session.execute(select(func.pg_notify(CANAL_PG, canal)))


async def tocar_al_confirmar(db: AsyncSession, canal: str) -> None:
    """Despierta a quien escucha el canal sin dejar un evento."""
    await db.execute(select(func.pg_notify(CANAL_PG, canal)))


@event.listens_for(Session, "after_soft_rollback")
def _descartar(session: Session, _anterior) -> None:
    session.info.pop(_PENDIENTES, None)


# --- avisos de Postgres ----------------------------------------------------------------------------


class Timbre:
    """Despierta a los streams de este proceso que escuchan un canal."""

    def __init__(self) -> None:
        self.conectado = False
        self.suscritos: dict[str, set[asyncio.Event]] = {}

    @contextmanager
    def suscribir(self, canales: Sequence[str]) -> Iterator[asyncio.Event]:
        sonido = asyncio.Event()
        for c in canales:
            self.suscritos.setdefault(c, set()).add(sonido)
        try:
            yield sonido
        finally:
            for c in canales:
                self.suscritos[c].discard(sonido)
                if not self.suscritos[c]:
                    del self.suscritos[c]

    def tocar(self, canal: str) -> None:
        for sonido in self.suscritos.get(canal, ()):
            sonido.set()

    def cambiar(self, conectado: bool) -> None:
        """Todos vuelven a consultar: pudo pasar algo mientras no había avisos."""
        self.conectado = conectado
        for canal in list(self.suscritos):
            self.tocar(canal)


timbre = Timbre()


async def escuchar_avisos(conectar: Callable[[], AbstractAsyncContextManager]) -> None:
    """Tarea de fondo: una sola conexión por proceso con LISTEN. Si se cae, los streams vuelven al sondeo."""
    espera = 1.0
    while True:
        try:
            async with conectar() as conexion:
                caida = asyncio.Event()
                conexion.add_termination_listener(lambda *_: caida.set())
                await conexion.add_listener(CANAL_PG, lambda _c, _pid, _canal, dato: timbre.tocar(dato))
                timbre.cambiar(True)
                espera = 1.0
                while not caida.is_set():
                    try:
                        async with asyncio.timeout(30):
                            await caida.wait()
                    except TimeoutError:
                        await conexion.execute("select 1", timeout=5)  # una conexión muerta no siempre avisa
        except Exception as e:  # noqa: BLE001 - se registra y se reintenta
            log.warning("avisos de Postgres interrumpidos: %s", type(e).__name__)
        finally:
            timbre.cambiar(False)
        await asyncio.sleep(espera)
        espera = min(espera * 2, 30.0)


# --- entregar --------------------------------------------------------------------------------------


async def eventos_desde(db: AsyncSession, canales: Sequence[str], desde_id: int, limite: int = 200) -> list[Evento]:
    filas = await db.scalars(
        select(Evento).where(Evento.canal.in_(canales), Evento.id > desde_id).order_by(Evento.id).limit(limite)
    )
    return list(filas)


async def ultimo_id(db: AsyncSession, canales: Sequence[str]) -> int:
    fila = await db.scalar(select(Evento.id).where(Evento.canal.in_(canales)).order_by(Evento.id.desc()).limit(1))
    return fila or 0


def mensaje(tipo: str, datos: Any = None, id: int | None = None) -> str:
    cabeza = f"id: {id}\n" if id is not None else ""
    return f"{cabeza}event: {tipo}\ndata: {json.dumps(datos or {}, default=str, ensure_ascii=False)}\n\n"


async def _tal_cual(_db: AsyncSession, eventos: list[Evento]) -> list[str]:
    return [mensaje(e.tipo, e.payload, e.id) for e in eventos]


async def stream(
    fabrica: async_sessionmaker[AsyncSession],
    canales: Sequence[str],
    desde_id: int | None,
    *,
    armar: Callable[[AsyncSession, list[Evento]], Awaitable[list[str]]] = _tal_cual,
    inicial: Callable[[AsyncSession, int], Awaitable[str]] | None = None,
    vigente: Callable[[AsyncSession], Awaitable[bool]] | None = None,
) -> AsyncIterator[str]:
    """Con `desde_id` reenvía lo que faltó; si no, manda el estado `inicial` y sigue de ahí.

    Empieza con `listo`: lo que la pantalla lea después de recibirlo ya no se cruza con un evento
    perdido. Termina con `fin` cuando `vigente` dice que ya no corresponde seguir: se revisa cada
    cierto tiempo y cuando suena un aviso que no trae eventos. Entre una consulta y otra no retiene
    ninguna conexión.
    """
    reloj = asyncio.get_running_loop().time
    with timbre.suscribir(canales) as sonido:
        primero = None
        if desde_id is None:
            async with fabrica() as db:
                desde_id = await ultimo_id(db, canales)
                primero = await inicial(db, desde_id) if inicial else None
        yield mensaje("listo", id=desde_id)
        if primero:
            yield primero
        ping_en, revisada = reloj() + PING_CADA_S, reloj()
        while True:
            sono = sonido.is_set()
            sonido.clear()  # antes de consultar: un aviso que llegue durante la consulta no se pierde
            sigue = True
            revisar_cada = RESPALDO_S if timbre.conectado else REVISAR_CADA_S
            async with fabrica() as db:
                nuevos = await eventos_desde(db, canales, desde_id)
                if vigente is not None and (reloj() - revisada >= revisar_cada or (sono and not nuevos)):
                    sigue, revisada = await vigente(db), reloj()
                mensajes = await armar(db, nuevos) if nuevos and sigue else []
            if not sigue:
                yield mensaje("fin")
                return
            for m in mensajes:
                yield m
            if nuevos:
                desde_id = nuevos[-1].id
                continue
            consultar_en = reloj() + (RESPALDO_S if timbre.conectado else INTERVALO_S)
            if vigente is not None:
                consultar_en = min(consultar_en, revisada + revisar_cada)
            while not sonido.is_set() and reloj() < consultar_en:
                with suppress(TimeoutError):
                    async with asyncio.timeout(max(0.0, min(consultar_en, ping_en) - reloj())):
                        await sonido.wait()
                if reloj() >= ping_en:
                    ping_en = reloj() + PING_CADA_S
                    yield mensaje("ping")


# --- limpieza --------------------------------------------------------------------------------------


async def purgar(fabrica: async_sessionmaker[AsyncSession], lote: int = 1000) -> int:
    """Borra lo que ya nadie va a pedir, por lotes para no bloquear la tabla."""
    limite, total = datetime.now(timezone.utc) - RETENCION, 0
    while True:
        async with fabrica() as db:
            viejos = select(Evento.id).where(Evento.creado_en < limite).order_by(Evento.creado_en).limit(lote).scalar_subquery()
            borrados = (await db.execute(delete(Evento).where(Evento.id.in_(viejos)))).rowcount
            await db.commit()
        total += borrados
        if borrados < lote:
            return total


async def ciclo_limpieza(fabrica_fn: Callable[[], async_sessionmaker[AsyncSession]]) -> None:
    while True:
        try:
            if n := await purgar(fabrica_fn()):
                log.info("eventos borrados: %s", n)
        except Exception:  # noqa: BLE001 - se registra y se reintenta en la siguiente vuelta
            log.exception("la limpieza de eventos falló")
        await asyncio.sleep(PURGAR_CADA_S)

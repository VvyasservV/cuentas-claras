"""Sesiones de mesa y comensales: abrir, unirse, autorizar, mover y cerrar.

Cada cambio sube la `version` de la sesión, escribe un evento y, si es sensible,
una fila de auditoría, todo en la misma transacción.
"""

from __future__ import annotations

import hmac
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import seguridad
from app.modelos import Auditoria, Comensal, Mesa, Pago, Restaurante, Ronda, SesionMesa, SolicitudCobro, UsuarioStaff
from app.servicios import consumo, tiempo_real

COLORES = ("#E4572E", "#17BEBB", "#FFC914", "#76B041", "#9C6ADE", "#F28AB2", "#2E86AB", "#C97B4A")
ACTIVAS = ("por_autorizar", "abierta", "cuenta_pedida")
CODIGO_FALLOS_MAX = 5
CODIGO_BLOQUEO = timedelta(minutes=10)
REABRIR_MAX = timedelta(minutes=30)


class ErrorSesion(Exception):
    def __init__(self, mensaje: str, codigo: int = 409):
        super().__init__(mensaje)
        self.mensaje = mensaje
        self.codigo = codigo


@dataclass
class Actor:
    tipo: str  # staff | comensal | sistema
    id: uuid.UUID | None = None


def _limpiar_alias(alias: str) -> str:
    alias = " ".join(alias.split())
    if not 1 <= len(alias) <= 40:
        raise ErrorSesion("El alias debe tener entre 1 y 40 caracteres", 422)
    return alias


async def mesa_por_qr(db: AsyncSession, qr_token: str) -> tuple[Mesa, Restaurante]:
    fila = (
        await db.execute(
            select(Mesa, Restaurante)
            .join(Restaurante, Restaurante.id == Mesa.restaurante_id)
            .where(Mesa.qr_token == qr_token, Mesa.activa.is_(True))
        )
    ).first()
    if fila is None:
        raise ErrorSesion("Esta mesa no existe", 404)
    return fila[0], fila[1]


async def sesion_activa(db: AsyncSession, mesa_id: uuid.UUID, bloquear: bool = False) -> SesionMesa | None:
    q = select(SesionMesa).where(SesionMesa.mesa_id == mesa_id, SesionMesa.estado.in_(ACTIVAS))
    if bloquear:
        q = q.with_for_update()
    return await db.scalar(q)


async def se_movio_de(db: AsyncSession, sesion: SesionMesa, mesa_id: uuid.UUID) -> bool:
    """¿El personal cambió esta cuenta desde esa mesa? Distingue un QR viejo de sentarse en otra mesa."""
    return bool(await db.scalar(
        select(Auditoria.id)
        .where(Auditoria.sesion_id == sesion.id, Auditoria.accion == "mover_mesa", Auditoria.antes["mesa_id"].astext == str(mesa_id))
        .limit(1)
    ))


async def _bloquear_mesa(db: AsyncSession, mesa_id: uuid.UUID) -> Mesa:
    """Serializa aperturas de la misma mesa: dos escaneos al mismo tiempo no abren dos sesiones."""
    mesa = await db.scalar(select(Mesa).where(Mesa.id == mesa_id).with_for_update())
    if mesa is None:
        raise ErrorSesion("Esta mesa no existe", 404)
    return mesa


async def bloquear_sesion(db: AsyncSession, sesion_id: uuid.UUID, restaurante_id: uuid.UUID | None = None) -> SesionMesa:
    q = select(SesionMesa).where(SesionMesa.id == sesion_id).with_for_update()
    if restaurante_id is not None:
        q = q.where(SesionMesa.restaurante_id == restaurante_id)
    sesion = await db.scalar(q)
    if sesion is None:
        raise ErrorSesion("Esta sesión no existe", 404)
    return sesion


def auditar(db: AsyncSession, sesion: SesionMesa, actor: Actor, accion: str, antes=None, despues=None) -> None:
    db.add(
        Auditoria(
            restaurante_id=sesion.restaurante_id,
            sesion_id=sesion.id,
            actor_tipo=actor.tipo,
            actor_id=actor.id,
            accion=accion,
            antes=antes,
            despues=despues,
        )
    )


async def snapshot(db: AsyncSession, sesion: SesionMesa, para_staff: bool = False, yo: uuid.UUID | None = None) -> dict[str, Any]:
    return (await snapshots(db, [sesion], para_staff, yo))[sesion.id]


async def snapshots(db: AsyncSession, sesiones: list[SesionMesa], para_staff: bool = False, yo: uuid.UUID | None = None) -> dict[uuid.UUID, dict[str, Any]]:
    """El estado completo de varias mesas, con las mismas consultas que para una."""
    if not sesiones:
        return {}
    ids = [s.id for s in sesiones]
    mesas = {m.id: m for m in await db.scalars(select(Mesa).where(Mesa.id.in_([s.mesa_id for s in sesiones])))}
    comensales: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for c in await db.scalars(select(Comensal).where(Comensal.sesion_id.in_(ids)).order_by(Comensal.unido_en, Comensal.id)):
        comensales[c.sesion_id].append({"id": str(c.id), "alias": c.alias, "color": c.color, "sin_telefono": c.sin_telefono})
    detalles = await consumo.detalles(db, ids)
    solicitudes: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    for a in await db.scalars(select(SolicitudCobro).where(SolicitudCobro.sesion_id.in_(ids), SolicitudCobro.estado == "abierta").order_by(SolicitudCobro.creado_en)):
        solicitudes[a.sesion_id].append({"id": str(a.id), "comensal_id": str(a.comensal_id), "forma": a.forma, "total_centavos": a.total_centavos})
    resultado = {}
    for s in sesiones:
        mesa = mesas[s.mesa_id]
        datos: dict[str, Any] = {
            "id": str(s.id),
            "mesa": {"id": str(mesa.id), "numero": mesa.numero},
            "estado": s.estado,
            "version": s.version,
            "comensales": comensales[s.id],
            "yo": str(yo) if yo else None,
            "solicitudes": solicitudes[s.id],
            **detalles[s.id],
        }
        restaurante = await db.get(Restaurante, s.restaurante_id)
        datos["pagada_en"] = s.pagada_en.isoformat() if s.pagada_en and restaurante.mesa_autonoma else None
        # Quien ya está en la mesa lo ve para invitar a los demás; si no se pide, no hace falta mostrarlo.
        if para_staff or restaurante.pide_codigo_sesion:
            datos["codigo_corto"] = s.codigo_corto
        if para_staff:
            datos["codigo_bloqueado"] = codigo_bloqueado(s)
        resultado[s.id] = datos
    return resultado


def stream_de_mesa(fabrica, sesion_id: uuid.UUID, restaurante_id: uuid.UUID, desde: int | None, yo: uuid.UUID | None = None):
    """Lo que ve el celular del comensal: el estado de la mesa y los cambios del menú.

    El evento solo dice que algo cambió; el estado se arma al entregarlo. Si se juntaron varios
    cambios llega uno, el más reciente.
    """

    async def estado(db: AsyncSession, evento_id: int) -> str:
        sesion = await db.get(SesionMesa, sesion_id)
        return tiempo_real.mensaje("sesion.snapshot", await snapshot(db, sesion, yo=yo), evento_id)

    async def armar(db: AsyncSession, eventos: list) -> list[str]:
        ultimo = max((e.id for e in eventos if e.tipo == "sesion.snapshot"), default=None)
        return [
            await estado(db, e.id) if e.id == ultimo else tiempo_real.mensaje(e.tipo, e.payload, e.id)
            for e in eventos
            if e.tipo != "sesion.snapshot" or e.id == ultimo
        ]

    async def vigente(db: AsyncSession) -> bool:
        cerrada_en = await db.scalar(select(SesionMesa.cerrada_en).where(SesionMesa.id == sesion_id))
        return cerrada_en is None or datetime.now(timezone.utc) - cerrada_en <= REABRIR_MAX

    canales = [tiempo_real.canal_sesion(sesion_id), tiempo_real.canal_menu(restaurante_id)]
    return tiempo_real.stream(fabrica, canales, desde, armar=armar, inicial=estado, vigente=vigente)


def codigo_bloqueado(sesion: SesionMesa) -> bool:
    return sesion.codigo_fallos >= CODIGO_FALLOS_MAX and datetime.now(timezone.utc) - sesion.codigo_fallos_desde < CODIGO_BLOQUEO


async def _revisar_codigo(db: AsyncSession, sesion: SesionMesa, codigo: str | None) -> None:
    """Con el candado de la sesión tomado, así que los intentos a la vez también se cuentan."""
    if codigo_bloqueado(sesion):
        raise ErrorSesion("Demasiados intentos. Pídele a tu mesero un código nuevo.", 429)
    if hmac.compare_digest((codigo or "").encode(), sesion.codigo_corto.encode()):
        sesion.codigo_fallos = 0
        return
    ahora = datetime.now(timezone.utc)
    if sesion.codigo_fallos == 0 or ahora - sesion.codigo_fallos_desde >= CODIGO_BLOQUEO:
        sesion.codigo_fallos, sesion.codigo_fallos_desde = 0, ahora
    sesion.codigo_fallos += 1
    if sesion.codigo_fallos == CODIGO_FALLOS_MAX:
        auditar(db, sesion, Actor("sistema"), "codigo.bloqueado", despues={"fallos": sesion.codigo_fallos})
        await cambio(db, sesion)  # el mesero lo ve en el piso
    await db.commit()
    raise ErrorSesion("El código de la mesa no coincide; pídeselo a tu mesero", 403)


async def nuevo_codigo(db: AsyncSession, staff: UsuarioStaff, sesion_id: uuid.UUID) -> SesionMesa:
    sesion = await bloquear_sesion(db, sesion_id, staff.restaurante_id)
    if sesion.estado == "cerrada":
        raise ErrorSesion("La mesa ya está cerrada")
    anterior = sesion.codigo_corto
    while sesion.codigo_corto == anterior:
        sesion.codigo_corto = seguridad.codigo_corto()
    sesion.codigo_fallos = 0
    auditar(db, sesion, Actor("staff", staff.id), "codigo.nuevo")
    await cambio(db, sesion)
    await db.commit()
    return sesion


async def minutos_sin_movimiento(db: AsyncSession, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    """Desde lo último que pasó en cada mesa: abrirla, unirse, pedir, avanzar una ronda o pagar."""
    def ultimo(columna, sesion_id):
        return select(func.max(columna)).where(sesion_id == SesionMesa.id).correlate(SesionMesa).scalar_subquery()

    ultima = func.greatest(
        SesionMesa.abierta_en,
        ultimo(Comensal.unido_en, Comensal.sesion_id),
        ultimo(Ronda.enviada_en, Ronda.sesion_id),
        ultimo(Ronda.estado_cambiado_en, Ronda.sesion_id),
        ultimo(Pago.creado_en, Pago.sesion_id),
    )
    filas = await db.execute(select(SesionMesa.id, func.extract("epoch", func.now() - ultima)).where(SesionMesa.id.in_(ids)))
    return {i: int(segundos // 60) for i, segundos in filas}


async def _revisar_pagada(db: AsyncSession, sesion: SesionMesa) -> bool:
    """Actualiza `pagada_en` y dice si la mesa acaba de quedar pagada. No la cierra: eso lo decide el mesero."""
    if sesion.estado not in ("abierta", "cuenta_pedida"):
        return False
    pagada = (await db.get(Restaurante, sesion.restaurante_id)).mesa_autonoma and await _pagada(db, sesion.id)
    antes = sesion.pagada_en
    if pagada != (antes is not None):
        sesion.pagada_en = datetime.now(timezone.utc) if pagada else None
        await db.flush()
    return pagada and antes is None


async def _pagada(db: AsyncSession, sesion_id: uuid.UUID) -> bool:
    """Pidieron algo, no se debe nada, no queda nada en el carrito y ningún cobro puede moverse todavía."""
    detalle = await consumo.detalle(db, sesion_id)
    if not detalle["cuenta"]["consumo_centavos"] or detalle["cuenta"]["saldo_centavos"] > 0 or detalle["carrito"]:
        return False
    return not await db.scalar(
        select(Pago.id).where(Pago.sesion_id == sesion_id, Pago.estado.in_(("creando_cobro", "pendiente", "en_revision"))).limit(1)
    )


async def cambio(db: AsyncSession, sesion: SesionMesa, tipo_piso: str = "sesion.actualizada", mesa_anterior: uuid.UUID | None = None) -> None:
    """Sube la versión y avisa a la mesa y al piso. Quien recibe el aviso lee el estado actual."""
    sesion.version += 1
    await db.flush()
    if await _revisar_pagada(db, sesion):
        tiempo_real.publicar(
            db, sesion.restaurante_id, tiempo_real.canal_piso(sesion.restaurante_id), "sesion.pagada",
            {"sesion_id": str(sesion.id), "mesas": [str(sesion.mesa_id)], "estado": sesion.estado}, sesion.version,
        )
    tiempo_real.publicar(
        db, sesion.restaurante_id, tiempo_real.canal_sesion(sesion.id), "sesion.snapshot", {"version": sesion.version}, sesion.version
    )
    tiempo_real.publicar(
        db,
        sesion.restaurante_id,
        tiempo_real.canal_piso(sesion.restaurante_id),
        tipo_piso,
        {"sesion_id": str(sesion.id), "mesas": [str(m) for m in (sesion.mesa_id, mesa_anterior) if m], "estado": sesion.estado},
        sesion.version,
    )


async def _nueva_sesion(db: AsyncSession, mesa: Mesa, estado: str, actor: Actor) -> SesionMesa:
    sesion = SesionMesa(
        restaurante_id=mesa.restaurante_id,
        mesa_id=mesa.id,
        estado=estado,
        codigo_corto=seguridad.codigo_corto(),
        version=0,
        abierta_por_staff=actor.id if actor.tipo == "staff" else None,
    )
    db.add(sesion)
    await db.flush()
    auditar(db, sesion, actor, "abrir_mesa", despues={"estado": estado})
    return sesion


async def _agregar_comensal(db: AsyncSession, sesion: SesionMesa, alias: str, *, sin_telefono: bool, staff_id=None) -> tuple[Comensal, str | None]:
    n = await db.scalar(select(func.count()).select_from(Comensal).where(Comensal.sesion_id == sesion.id))
    token = None if sin_telefono else seguridad.nuevo_token()
    comensal = Comensal(
        sesion_id=sesion.id,
        alias=_limpiar_alias(alias),
        color=COLORES[n % len(COLORES)],
        token_hash=seguridad.hash_token(token) if token else None,
        sin_telefono=sin_telefono,
        creado_por_staff=staff_id,
    )
    db.add(comensal)
    await db.flush()
    return comensal, token


async def unirse(db: AsyncSession, qr_token: str, alias: str, codigo: str | None = None) -> tuple[SesionMesa, Comensal, str]:
    """Un comensal escanea el QR. Abre la sesión si el restaurante lo permite."""
    mesa, restaurante = await mesa_por_qr(db, qr_token)
    await _bloquear_mesa(db, mesa.id)
    sesion = await sesion_activa(db, mesa.id, bloquear=True)

    if sesion is None:
        if restaurante.apertura_sesion == "mesero":
            raise ErrorSesion("Pide a tu mesero que abra la mesa")
        estado = "abierta" if restaurante.apertura_sesion == "cliente" else "por_autorizar"
        sesion = await _nueva_sesion(db, mesa, estado, Actor("sistema"))
    elif restaurante.pide_codigo_sesion:
        await _revisar_codigo(db, sesion, codigo)

    comensal, token = await _agregar_comensal(db, sesion, alias, sin_telefono=False)
    await cambio(db, sesion, "sesion.abierta" if sesion.version == 0 else "sesion.actualizada")
    await db.commit()
    return sesion, comensal, token


async def comensal_por_token(db: AsyncSession, token: str | None) -> Comensal | None:
    if not token:
        return None
    return await db.scalar(select(Comensal).where(Comensal.token_hash == seguridad.hash_token(token)))


async def abrir_por_mesero(db: AsyncSession, staff: UsuarioStaff, mesa_id: uuid.UUID) -> SesionMesa:
    mesa = await _bloquear_mesa(db, mesa_id)
    if mesa.restaurante_id != staff.restaurante_id:
        raise ErrorSesion("Esta mesa no existe", 404)
    actor = Actor("staff", staff.id)
    sesion = await sesion_activa(db, mesa.id, bloquear=True)
    if sesion is None:
        sesion = await _nueva_sesion(db, mesa, "abierta", actor)
        await cambio(db, sesion, "sesion.abierta")
    elif sesion.estado == "por_autorizar":
        sesion.estado = "abierta"
        sesion.abierta_por_staff = staff.id
        auditar(db, sesion, actor, "autorizar_mesa", {"estado": "por_autorizar"}, {"estado": "abierta"})
        await cambio(db, sesion)
    else:
        raise ErrorSesion("La mesa ya está abierta")
    await db.commit()
    return sesion


async def comensal_sin_telefono(db: AsyncSession, staff: UsuarioStaff, sesion_id: uuid.UUID, alias: str) -> Comensal:
    sesion = await bloquear_sesion(db, sesion_id, staff.restaurante_id)
    if sesion.estado == "cerrada":
        raise ErrorSesion("La mesa ya está cerrada")
    comensal, _ = await _agregar_comensal(db, sesion, alias, sin_telefono=True, staff_id=staff.id)
    await cambio(db, sesion)
    await db.commit()
    return comensal


async def mover(db: AsyncSession, staff: UsuarioStaff, sesion_id: uuid.UUID, mesa_destino_id: uuid.UUID) -> SesionMesa:
    sesion = await bloquear_sesion(db, sesion_id, staff.restaurante_id)
    if sesion.estado == "cerrada":
        raise ErrorSesion("La mesa ya está cerrada")
    destino = await _bloquear_mesa(db, mesa_destino_id)
    if destino.restaurante_id != staff.restaurante_id or not destino.activa:
        raise ErrorSesion("Esa mesa no existe", 404)
    if destino.id == sesion.mesa_id:
        raise ErrorSesion("La sesión ya está en esa mesa", 422)
    if await sesion_activa(db, destino.id) is not None:
        raise ErrorSesion("La mesa destino está ocupada")
    anterior = sesion.mesa_id
    antes = {"mesa_id": str(anterior)}
    sesion.mesa_id = destino.id
    auditar(db, sesion, Actor("staff", staff.id), "mover_mesa", antes, {"mesa_id": str(destino.id)})
    await cambio(db, sesion, mesa_anterior=anterior)
    await db.commit()
    return sesion


async def pedir_cuenta(db: AsyncSession, sesion_id: uuid.UUID) -> SesionMesa:
    sesion = await bloquear_sesion(db, sesion_id)
    if sesion.estado != "abierta":
        raise ErrorSesion("Solo se puede pedir la cuenta de una mesa abierta")
    sesion.estado = "cuenta_pedida"
    await cambio(db, sesion)
    await db.commit()
    return sesion


async def cerrar(db: AsyncSession, staff: UsuarioStaff, sesion_id: uuid.UUID, motivo: str | None) -> SesionMesa:
    """El mesero confirma el cierre. Con saldo pendiente exige motivo y queda en auditoría."""
    sesion = await bloquear_sesion(db, sesion_id, staff.restaurante_id)
    if sesion.estado == "cerrada":
        raise ErrorSesion("La mesa ya está cerrada")
    saldo_pendiente = await consumo.saldo_pendiente(db, sesion.id)  # bajo el candado de la sesión
    motivo = (motivo or "").strip() or None
    if saldo_pendiente > 0 and not motivo:
        raise ErrorSesion("La mesa tiene saldo pendiente; escribe el motivo para cerrarla", 422)
    saldos = await consumo.saldos_a_favor(db, sesion.id)
    if any(v > 0 for v in saldos.values()):
        # La autorización vale por los montos que vio el dueño: si alguno creció, hace falta otra.
        autorizado = await db.scalar(
            select(Auditoria.despues)
            .where(Auditoria.sesion_id == sesion.id, Auditoria.accion == "credito.conservado")
            .order_by(Auditoria.id.desc())
            .limit(1)
        )
        montos = (autorizado or {}).get("saldos", {})
        if any(v > montos.get(quien, 0) for quien, v in saldos.items()):
            raise ErrorSesion("Hay saldo a favor: el dueño tiene que devolverlo o autorizar que se conserve como crédito")
    antes = {"estado": sesion.estado, "saldo_pendiente": saldo_pendiente}
    sesion.estado = "cerrada"
    sesion.cerrada_por_staff = staff.id
    sesion.cerrada_en = datetime.now(timezone.utc)
    sesion.motivo_cierre = motivo
    auditar(db, sesion, Actor("staff", staff.id), "cerrar_mesa", antes, {"estado": "cerrada", "motivo": motivo, "saldo_a_favor": saldos})
    await cambio(db, sesion, "sesion.cerrada")
    await db.commit()
    return sesion


async def reabrir(db: AsyncSession, staff: UsuarioStaff, sesion_id: uuid.UUID, motivo: str) -> SesionMesa:
    """Mesero o dueño, con motivo, dentro de 30 min y solo si la mesa no tiene otra sesión activa."""
    motivo = (motivo or "").strip()
    if not motivo:
        raise ErrorSesion("Escribe por qué se reabre la mesa", 422)
    sesion = await bloquear_sesion(db, sesion_id, staff.restaurante_id)
    if sesion.estado != "cerrada":
        raise ErrorSesion("La mesa no está cerrada")
    if sesion.cerrada_en is None or datetime.now(timezone.utc) - sesion.cerrada_en > REABRIR_MAX:
        raise ErrorSesion("Solo se puede reabrir dentro de los 30 minutos después de cerrar")
    await _bloquear_mesa(db, sesion.mesa_id)
    if await sesion_activa(db, sesion.mesa_id) is not None:
        raise ErrorSesion("La mesa ya tiene otra cuenta abierta")
    antes = {"estado": "cerrada", "cerrada_en": sesion.cerrada_en.isoformat(), "motivo_cierre": sesion.motivo_cierre}
    sesion.estado = "abierta"
    sesion.cerrada_en = None
    sesion.cerrada_por_staff = None
    sesion.motivo_cierre = None
    auditar(db, sesion, Actor("staff", staff.id), "reabrir_mesa", antes, {"motivo": motivo})
    await cambio(db, sesion, "sesion.reabierta")
    await db.commit()
    return sesion

"""Tablas de la base: restaurante, personal, menú, mesas, sesiones, comensales,
consumo (rondas e items), asignación (porciones), eventos y auditoría.
Los pagos llegan en la fase 4."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _ahora() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


APERTURAS = ("mesero", "cliente", "cliente_autorizado")
ROLES = ("dueno", "mesero", "cocina")
ESTADOS_SESION = ("por_autorizar", "abierta", "cuenta_pedida", "cerrada")
ESTADOS_RONDA = ("nuevo", "preparando", "listo", "entregado")


def _en(col: str, valores: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in valores)})"


class Restaurante(Base):
    __tablename__ = "restaurante"
    __table_args__ = (
        CheckConstraint(_en("modo_cocina", ("al_enviar", "al_pagar")), name="ck_restaurante_modo_cocina"),
        CheckConstraint(_en("apertura_sesion", APERTURAS), name="ck_restaurante_apertura"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    nombre: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    zona_horaria: Mapped[str] = mapped_column(String(60), default="America/Mexico_City")
    pey_api_key_cifrada: Mapped[str | None] = mapped_column(Text)
    pey_webhook_secret_cifrado: Mapped[str | None] = mapped_column(Text)
    modo_cocina: Mapped[str] = mapped_column(String(20), default="al_enviar")
    apertura_sesion: Mapped[str] = mapped_column(String(20), default="cliente")
    comensal_puede_enviar: Mapped[bool] = mapped_column(Boolean, default=True)
    pide_codigo_sesion: Mapped[bool] = mapped_column(Boolean, default=False)
    creado_en: Mapped[datetime] = _ahora()


class UsuarioStaff(Base):
    __tablename__ = "usuario_staff"
    __table_args__ = (CheckConstraint(_en("rol", ROLES), name="ck_staff_rol"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    nombre: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(Text)
    rol: Mapped[str] = mapped_column(String(10))
    activo: Mapped[bool] = mapped_column(Boolean, default=True)
    creado_en: Mapped[datetime] = _ahora()


class Categoria(Base):
    __tablename__ = "categoria"

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    nombre: Mapped[str] = mapped_column(String(80))
    orden: Mapped[int] = mapped_column(Integer, default=0)
    activa: Mapped[bool] = mapped_column(Boolean, default=True)


class Platillo(Base):
    __tablename__ = "platillo"
    __table_args__ = (CheckConstraint("precio_centavos > 0", name="ck_platillo_precio"),)

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    categoria_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("categoria.id"), index=True)
    nombre: Mapped[str] = mapped_column(String(120))
    descripcion: Mapped[str] = mapped_column(Text, default="")
    precio_centavos: Mapped[int] = mapped_column(Integer)
    foto_url: Mapped[str | None] = mapped_column(Text)
    disponible: Mapped[bool] = mapped_column(Boolean, default=True)
    archivado: Mapped[bool] = mapped_column(Boolean, default=False)
    orden: Mapped[int] = mapped_column(Integer, default=0)
    actualizado_en: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Mesa(Base):
    __tablename__ = "mesa"

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    numero: Mapped[str] = mapped_column(String(20))
    qr_token: Mapped[str] = mapped_column(String(64), unique=True)
    activa: Mapped[bool] = mapped_column(Boolean, default=True)


class SesionMesa(Base):
    """Una visita a la mesa, de que se abre a que queda pagada."""

    __tablename__ = "sesion_mesa"
    __table_args__ = (
        CheckConstraint(_en("estado", ESTADOS_SESION), name="ck_sesion_estado"),
        Index("uq_sesion_activa_por_mesa", "mesa_id", unique=True, postgresql_where=text("estado <> 'cerrada'")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    mesa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("mesa.id"), index=True)
    estado: Mapped[str] = mapped_column(String(20))
    codigo_corto: Mapped[str] = mapped_column(String(4))
    version: Mapped[int] = mapped_column(Integer, default=1)
    abierta_por_staff: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    cerrada_por_staff: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    motivo_cierre: Mapped[str | None] = mapped_column(Text)
    abierta_en: Mapped[datetime] = _ahora()
    cerrada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Comensal(Base):
    __tablename__ = "comensal"

    id: Mapped[uuid.UUID] = _uuid_pk()
    sesion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sesion_mesa.id"), index=True)
    alias: Mapped[str] = mapped_column(String(40))
    color: Mapped[str] = mapped_column(String(7))
    token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    sin_telefono: Mapped[bool] = mapped_column(Boolean, default=False)
    creado_por_staff: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    unido_en: Mapped[datetime] = _ahora()


class Ronda(Base):
    """Un envío a cocina. Llega al KDS en cuanto se confirma, aunque nadie haya pagado."""

    __tablename__ = "ronda"
    __table_args__ = (
        CheckConstraint(_en("estado", ESTADOS_RONDA), name="ck_ronda_estado"),
        Index("uq_ronda_numero", "sesion_id", "numero", unique=True),
        Index("ix_ronda_kds", "restaurante_id", "estado", "enviada_en"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"))
    sesion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sesion_mesa.id"), index=True)
    numero: Mapped[int] = mapped_column(Integer)
    enviada_por_comensal: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("comensal.id"))
    enviada_por_staff: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    estado: Mapped[str] = mapped_column(String(12), default="nuevo")
    enviada_en: Mapped[datetime] = _ahora()
    estado_cambiado_en: Mapped[datetime] = _ahora()


class Item(Base):
    """Consumo: qué se pidió y cuánto cuesta. ronda_id NULL = sigue en el carrito."""

    __tablename__ = "item"
    __table_args__ = (
        CheckConstraint("precio_unitario_centavos > 0", name="ck_item_precio"),
        CheckConstraint("cantidad > 0", name="ck_item_cantidad"),
        Index("ix_item_carrito", "sesion_id", postgresql_where=text("ronda_id IS NULL")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    sesion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sesion_mesa.id"), index=True)
    ronda_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ronda.id"), index=True)
    platillo_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("platillo.id"))
    agregado_por_comensal: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("comensal.id"))
    agregado_por_staff: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    nombre_snapshot: Mapped[str] = mapped_column(String(120))
    precio_unitario_centavos: Mapped[int] = mapped_column(Integer)
    cantidad: Mapped[int] = mapped_column(Integer)
    notas: Mapped[str] = mapped_column(String(200), default="")
    cancelado: Mapped[bool] = mapped_column(Boolean, default=False)
    cancelado_por_staff: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    motivo_cancelacion: Mapped[str | None] = mapped_column(Text)
    creado_en: Mapped[datetime] = _ahora()


class Porcion(Base):
    """Asignación: cuánto de un item le toca a un comensal. Se recalcula al cambiar partes."""

    __tablename__ = "porcion"
    __table_args__ = (
        CheckConstraint("partes > 0", name="ck_porcion_partes"),
        CheckConstraint("monto_centavos >= 0", name="ck_porcion_monto"),
        Index("uq_porcion_item_comensal", "item_id", "comensal_id", unique=True),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"), index=True)
    comensal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("comensal.id"), index=True)
    partes: Mapped[int] = mapped_column(Integer, default=1)
    monto_centavos: Mapped[int] = mapped_column(Integer)


class Evento(Base):
    """Cada cambio que se avisa por SSE. Se escribe en la misma transacción que el cambio."""

    __tablename__ = "evento"
    __table_args__ = (Index("ix_evento_canal_id", "canal", "id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"))
    canal: Mapped[str] = mapped_column(String(80))
    tipo: Mapped[str] = mapped_column(String(60))
    sesion_version: Mapped[int | None] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSONB)
    creado_en: Mapped[datetime] = _ahora()


class Auditoria(Base):
    """Solo se inserta, nunca se edita."""

    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    sesion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sesion_mesa.id"), index=True)
    actor_tipo: Mapped[str] = mapped_column(String(10))  # staff | comensal | sistema
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    accion: Mapped[str] = mapped_column(String(60))
    antes: Mapped[dict | None] = mapped_column(JSONB)
    despues: Mapped[dict | None] = mapped_column(JSONB)
    creado_en: Mapped[datetime] = _ahora()

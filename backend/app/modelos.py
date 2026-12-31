"""Tablas de la base: restaurante, personal, menú, mesas, sesiones, comensales,
consumo (rondas e items), asignación (porciones), pagos, webhooks, eventos y auditoría."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    LargeBinary,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Sequence,
    String,
    UniqueConstraint,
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
METODOS_PAGO = ("codi", "efectivo", "terminal", "spei", "saldo")
FORMAS_EN_MESA = ("efectivo", "tarjeta", "wallet", "spei")
OPCIONES_PAGO = ("mis_platillos", "dividir", "toda_la_cuenta", "otra_cantidad")
ESTADOS_PAGO = ("creando_cobro", "pendiente", "pagado", "expirado", "fallido", "cancelado", "en_revision")
# Estados que todavía apartan porciones (ver servicios/consumo.py).
ESTADOS_RESERVA = ("creando_cobro", "pendiente")
TIPOS_SALDO = ("excedente_pago", "cancelacion", "uso", "devolucion", "ajuste")
ESTADOS_PROPUESTA = ("pendiente", "aceptada", "rechazada", "retirada")
ESTADOS_INCIDENCIA = ("abierta", "resuelta", "descartada")

# Folios cortos y crecientes para tickets, numRef de pey (1 a 7 dígitos) y facturación futura.
folio_sesion = Sequence("folio_sesion_seq", start=1)
folio_pago = Sequence("folio_pago_seq", start=1)


def _en(col: str, valores: tuple[str, ...]) -> str:
    return f"{col} IN ({', '.join(repr(v) for v in valores)})"


class Restaurante(Base):
    __tablename__ = "restaurante"
    __table_args__ = (
        CheckConstraint(_en("apertura_sesion", APERTURAS), name="ck_restaurante_apertura"),
        CheckConstraint("vigencia_qr_s BETWEEN 360 AND 3600", name="ck_restaurante_vigencia_qr"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    nombre: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    zona_horaria: Mapped[str] = mapped_column(String(60), default="America/Mexico_City")
    pey_api_key_cifrada: Mapped[str | None] = mapped_column(Text)
    pey_webhook_secret_cifrado: Mapped[str | None] = mapped_column(Text)
    # Desde cuándo pey rechaza la llave (o ya no se puede descifrar); vacío = sin problema conocido.
    pey_llave_rechazada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Un restaurante nuevo empieza cerrado: el mesero autoriza cada mesa y el código evita que se una
    # cualquiera con una foto del QR. El dueño lo cambia en Panel → Acceso.
    apertura_sesion: Mapped[str] = mapped_column(String(20), default="cliente_autorizado")
    comensal_puede_enviar: Mapped[bool] = mapped_column(Boolean, default=True)
    pide_codigo_sesion: Mapped[bool] = mapped_column(Boolean, default=True)
    # Platillos que los comensales pueden mandar en 15 min sin el mesero; vacío = sin tope.
    max_unidades_ronda: Mapped[int | None] = mapped_column(Integer, default=40)
    # Apagado: cada pantalla manda su propio número de personas al dividir, como antes.
    dividir_por_acuerdo: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Cada quien acepta su parte desde su celular y el mesero recibe un aviso cuando la mesa está pagada.
    mesa_autonoma: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # pey pide al menos 360 s; 10 min por defecto (decisión del 12 dic).
    vigencia_qr_s: Mapped[int] = mapped_column(Integer, default=600, server_default="600")
    # Ofrece mandar el cobro CoDi como notificación al banco del comensal, además del QR.
    cobro_a_banco: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Tema y textos del menú, y ajustes de la impresora de tickets (ver servicios/marca.py).
    marca: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    impresion: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # Qué se acepta además de CoDi y la cuenta para transferencias (ver servicios/formas_pago.py).
    formas_pago: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    # Nombre, domicilio y contacto de quien responde por los datos (servicios/privacidad.py).
    privacidad: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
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


class SesionStaff(Base):
    """Un dispositivo donde alguien del personal entró. Borrar la fila lo saca (ver servicios/personal.py)."""

    __tablename__ = "sesion_staff"

    id: Mapped[uuid.UUID] = _uuid_pk()
    staff_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("usuario_staff.id", ondelete="CASCADE"), index=True)
    creada_en: Mapped[datetime] = _ahora()
    vence_en: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LimiteIntentos(Base):
    """Cuántas veces se intentó algo desde `inicio` (ver servicios/limites.py)."""

    __tablename__ = "limite_intentos"

    clave: Mapped[str] = mapped_column(String(64), primary_key=True)
    inicio: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    cuenta: Mapped[int] = mapped_column(Integer)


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
    codigo_fallos: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    codigo_fallos_desde: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    folio: Mapped[int] = mapped_column(BigInteger, folio_sesion, server_default=folio_sesion.next_value(), unique=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    # Llegó dinero después de cerrar: el dueño lo revisa; la mesa no se reabre sola.
    requiere_ajuste: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Desde cuándo no falta nada por pagar; vacío otra vez si piden algo más. Solo con `mesa_autonoma`.
    pagada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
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
        Index("uq_item_cliente", "sesion_id", "cliente_item_id", unique=True),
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
    # Lo genera la pantalla una vez por alta: si el envío se repite, no agrega otro platillo.
    cliente_item_id: Mapped[str | None] = mapped_column(String(80))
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
    # Quien deja de compartir conserva su fila en 0: un cobro anterior puede seguir apuntando a ella.
    retirada: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class PropuestaReparto(Base):
    """Reparto que haría pagar más a otra persona: se aplica cuando todas las afectadas aceptan."""

    __tablename__ = "propuesta_reparto"
    __table_args__ = (
        CheckConstraint(_en("estado", ESTADOS_PROPUESTA), name="ck_propuesta_estado"),
        Index("uq_propuesta_pendiente", "item_id", unique=True, postgresql_where=text("estado = 'pendiente'")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    sesion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sesion_mesa.id"), index=True)
    item_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("item.id", ondelete="CASCADE"))
    propuesta_por: Mapped[uuid.UUID] = mapped_column(ForeignKey("comensal.id"))
    participantes: Mapped[list] = mapped_column(JSONB)  # [{comensal_id, partes}]
    por_aceptar: Mapped[list] = mapped_column(JSONB)  # ids de quienes faltan de aceptar
    estado: Mapped[str] = mapped_column(String(10), default="pendiente", server_default="pendiente")
    creada_en: Mapped[datetime] = _ahora()
    resuelta_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Division(Base):
    """Entre cuántos divide la mesa. Cada pago con division_id toma una parte (ver servicios/division.py)."""

    __tablename__ = "division"
    __table_args__ = (
        CheckConstraint("personas BETWEEN 1 AND 50", name="ck_division_personas"),
        Index("uq_division_activa", "sesion_id", unique=True, postgresql_where=text("terminada_en IS NULL")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    sesion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sesion_mesa.id"))
    personas: Mapped[int] = mapped_column(Integer)
    acordada_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("comensal.id"))  # vacío = el mesero
    creada_en: Mapped[datetime] = _ahora()
    terminada_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DivisionRespuesta(Base):
    """Quién aceptó su parte. Vale para el número de personas que vio: si cambia, hay que responder otra vez."""

    __tablename__ = "division_respuesta"

    division_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("division.id"), primary_key=True)
    comensal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("comensal.id"), primary_key=True)
    personas: Mapped[int] = mapped_column(Integer)
    acepta: Mapped[bool] = mapped_column(Boolean)
    en: Mapped[datetime] = _ahora()


class Pago(Base):
    """Dinero que entró (o que se espera). La propina va aparte y nunca toca porciones.

    total = monto_consumo + propina; monto_consumo = suma(aplicaciones) + sobrante.
    La segunda igualdad cruza tablas y la revisa un trigger diferido (migración 0005).
    """

    __tablename__ = "pago"
    __table_args__ = (
        CheckConstraint(_en("metodo", METODOS_PAGO), name="ck_pago_metodo"),
        CheckConstraint(_en("opcion", OPCIONES_PAGO), name="ck_pago_opcion"),
        CheckConstraint(_en("estado", ESTADOS_PAGO), name="ck_pago_estado"),
        CheckConstraint(_en("canal", ("qr", "banco")), name="ck_pago_canal"),
        CheckConstraint(
            "monto_consumo_centavos > 0 AND propina_centavos >= 0 AND sobrante_centavos >= 0 "
            "AND sobrante_centavos <= monto_consumo_centavos",
            name="ck_pago_montos",
        ),
        CheckConstraint("total_centavos = monto_consumo_centavos + propina_centavos", name="ck_pago_total"),
        # CoDi siempre tiene llave de idempotencia; lo que registra el personal, identificador de operación.
        CheckConstraint("metodo <> 'codi' OR idempotency_key IS NOT NULL", name="ck_pago_codi_llave"),
        CheckConstraint("metodo NOT IN ('efectivo', 'terminal', 'spei') OR operacion_id IS NOT NULL", name="ck_pago_manual_operacion"),
        CheckConstraint("metodo NOT IN ('efectivo', 'terminal', 'spei', 'saldo') OR estado = 'pagado'", name="ck_pago_manual_pagado"),
        CheckConstraint("idempotency_key IS NULL OR idempotency_hash IS NOT NULL", name="ck_pago_llave_hash"),
        UniqueConstraint("restaurante_id", "idempotency_key", name="uq_pago_idempotencia"),
        UniqueConstraint("restaurante_id", "operacion_id", name="uq_pago_operacion"),
        Index("ix_pago_sesion_estado", "sesion_id", "estado"),
        # Un solo intento activo por pagador en la sesión.
        Index(
            "uq_pago_activo_por_pagador",
            "sesion_id",
            "pagador_id",
            unique=True,
            postgresql_where=text("estado IN ('creando_cobro', 'pendiente')"),
        ),
        Index("ix_pago_division", "division_id", postgresql_where=text("division_id IS NOT NULL")),
        Index("ix_pago_pendientes_vencen", "expira_en", postgresql_where=text("estado = 'pendiente'")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    folio: Mapped[int] = mapped_column(BigInteger, folio_pago, server_default=folio_pago.next_value(), unique=True)
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    sesion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sesion_mesa.id"))
    # Quién paga y, si es distinto, cuyas porciones se cubren primero.
    pagador_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("comensal.id"))
    beneficiario_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("comensal.id"))
    metodo: Mapped[str] = mapped_column(String(10))
    opcion: Mapped[str] = mapped_column(String(20))
    division_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("division.id"))
    monto_consumo_centavos: Mapped[int] = mapped_column(Integer)
    propina_centavos: Mapped[int] = mapped_column(Integer, default=0)
    total_centavos: Mapped[int] = mapped_column(Integer)
    sobrante_centavos: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    estado: Mapped[str] = mapped_column(String(15))
    idempotency_key: Mapped[str | None] = mapped_column(String(80))
    # sha256 del cuerpo: la misma llave con otro contenido se rechaza.
    idempotency_hash: Mapped[str | None] = mapped_column(String(64))
    operacion_id: Mapped[str | None] = mapped_column(String(80))
    referencia: Mapped[str | None] = mapped_column(String(80))  # voucher de terminal, folio externo
    # Cómo se entregó el cobro CoDi. En un QR `pey_cobro_id` es su IDC; en uno al banco, la transacción.
    canal: Mapped[str] = mapped_column(String(5), default="qr", server_default="qr")
    pey_cobro_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    pey_transaccion_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    num_ref: Mapped[str | None] = mapped_column(String(7))
    qr_string: Mapped[str | None] = mapped_column(Text)
    qr_image: Mapped[str | None] = mapped_column(Text)
    clave_rastreo: Mapped[str | None] = mapped_column(String(60))
    motivo: Mapped[str | None] = mapped_column(Text)  # por qué falló, se canceló o está en revisión
    resolucion: Mapped[dict | None] = mapped_column(JSONB)  # evidencia de la consulta a pey al resolver
    registrado_por_staff: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    creado_en: Mapped[datetime] = _ahora()
    expira_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pagado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revisado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # última consulta a pey
    # Barrido: cuándo le toca otra consulta y cuántas veces pey dio una respuesta que no se arregla sola.
    proximo_intento_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consultas_rechazadas: Mapped[int] = mapped_column(Integer, default=0, server_default="0")


class SolicitudCobro(Base):
    """Un comensal avisa que quiere pagar en la mesa. No es dinero: el pago nace al confirmarlo el personal."""

    __tablename__ = "solicitud_cobro"
    __table_args__ = (
        CheckConstraint(_en("forma", FORMAS_EN_MESA), name="ck_solicitud_forma"),
        CheckConstraint(_en("estado", ("abierta", "cobrada", "cancelada")), name="ck_solicitud_estado"),
        CheckConstraint("(estado = 'cobrada') = (pago_id IS NOT NULL)", name="ck_solicitud_pago"),
        CheckConstraint("total_centavos > 0", name="ck_solicitud_total"),
        Index("uq_solicitud_abierta", "comensal_id", unique=True, postgresql_where=text("estado = 'abierta'")),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"))
    sesion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sesion_mesa.id"), index=True)
    comensal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("comensal.id"))
    forma: Mapped[str] = mapped_column(String(10))
    opcion: Mapped[str] = mapped_column(String(20))
    personas: Mapped[int | None] = mapped_column(Integer)
    monto_centavos: Mapped[int | None] = mapped_column(Integer)
    propina_porcentaje: Mapped[int | None] = mapped_column(Integer)
    total_centavos: Mapped[int] = mapped_column(Integer)  # lo que vio quien paga; se compara al cobrar
    estado: Mapped[str] = mapped_column(String(10))
    pago_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pago.id"))
    creado_en: Mapped[datetime] = _ahora()
    atendida_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AplicacionPago(Base):
    """A qué porciones se aplica (o reserva) cada pago."""

    __tablename__ = "aplicacion_pago"
    __table_args__ = (CheckConstraint("monto_centavos > 0", name="ck_aplicacion_monto"),)

    pago_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("pago.id", ondelete="CASCADE"), primary_key=True)
    porcion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("porcion.id"), primary_key=True, index=True)
    monto_centavos: Mapped[int] = mapped_column(Integer)


class MovimientoSaldo(Base):
    """Libro del saldo a favor: solo se insertan filas. El saldo es la suma de los movimientos."""

    __tablename__ = "movimiento_saldo"
    __table_args__ = (
        CheckConstraint(_en("tipo", TIPOS_SALDO), name="ck_saldo_tipo"),
        CheckConstraint(
            "(tipo IN ('excedente_pago', 'cancelacion') AND monto_centavos > 0) "
            "OR (tipo IN ('uso', 'devolucion') AND monto_centavos < 0) "
            "OR (tipo = 'ajuste' AND monto_centavos <> 0)",
            name="ck_saldo_signo",
        ),
        CheckConstraint("tipo <> 'devolucion' OR (referencia IS NOT NULL AND staff_id IS NOT NULL)", name="ck_saldo_devolucion"),
        CheckConstraint("tipo <> 'ajuste' OR (motivo IS NOT NULL AND staff_id IS NOT NULL)", name="ck_saldo_ajuste"),
        Index("uq_saldo_devolucion_ref", "restaurante_id", "referencia", unique=True, postgresql_where=text("tipo = 'devolucion'")),
        Index("ix_saldo_sesion_comensal", "sesion_id", "comensal_id"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    sesion_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("sesion_mesa.id"))
    comensal_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("comensal.id"))
    tipo: Mapped[str] = mapped_column(String(15))
    monto_centavos: Mapped[int] = mapped_column(Integer)
    pago_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pago.id"))
    item_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("item.id"))
    origen_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("movimiento_saldo.id"))
    referencia: Mapped[str | None] = mapped_column(String(80))
    motivo: Mapped[str | None] = mapped_column(Text)
    staff_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    creado_en: Mapped[datetime] = _ahora()


class IncidenciaCobro(Base):
    """Dinero que pey reporta y no corresponde a ningún pago nuestro. Nunca se aplica solo."""

    __tablename__ = "incidencia_cobro"
    __table_args__ = (
        CheckConstraint(_en("estado", ESTADOS_INCIDENCIA), name="ck_incidencia_estado"),
        CheckConstraint("estado = 'abierta' OR (resuelto_por IS NOT NULL AND resolucion IS NOT NULL)", name="ck_incidencia_resuelta"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    transaccion_id: Mapped[str] = mapped_column(String(80), unique=True)
    pey_cobro_id: Mapped[str | None] = mapped_column(String(80))
    monto_centavos: Mapped[int | None] = mapped_column(Integer)
    moneda: Mapped[str | None] = mapped_column(String(3))
    payload: Mapped[dict] = mapped_column(JSONB)
    estado: Mapped[str] = mapped_column(String(10), default="abierta", server_default="abierta")
    sesion_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("sesion_mesa.id"))
    resolucion: Mapped[dict | None] = mapped_column(JSONB)
    resuelto_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("usuario_staff.id"))
    resuelto_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    creado_en: Mapped[datetime] = _ahora()


class WebhookRecibido(Base):
    __tablename__ = "webhook_recibido"

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"))
    evento_id: Mapped[str] = mapped_column(String(120), unique=True)
    tipo: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSONB)
    resultado: Mapped[str | None] = mapped_column(String(120))
    recibido_en: Mapped[datetime] = _ahora()
    procesado_en: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Evento(Base):
    """Cada cambio que se avisa por SSE. Se escribe en la misma transacción que el cambio."""

    __tablename__ = "evento"
    __table_args__ = (Index("ix_evento_canal_id", "canal", "id"), Index("ix_evento_creado_en", "creado_en"))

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


class Imagen(Base):
    """Fotos de platillos, fondo, portada y logo. Van en la base porque el disco de Render
    gratis se borra en cada despliegue; el navegador las comprime antes de subirlas."""

    __tablename__ = "imagen"
    __table_args__ = (
        CheckConstraint("octet_length(datos) <= 1572864", name="ck_imagen_tamano"),
        CheckConstraint("mime in ('image/webp','image/jpeg','image/png')", name="ck_imagen_mime"),
        CheckConstraint("octet_length(chica) <= 204800", name="ck_imagen_chica"),
    )

    id: Mapped[uuid.UUID] = _uuid_pk()
    restaurante_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("restaurante.id"), index=True)
    mime: Mapped[str] = mapped_column(String(20))
    datos: Mapped[bytes] = mapped_column(LargeBinary)
    chica: Mapped[bytes | None] = mapped_column(LargeBinary)  # miniatura para la lista del menú
    creado_en: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

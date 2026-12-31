"""Pagar en la mesa: qué formas acepta el restaurante, los avisos de los comensales y la transferencia.

Revision ID: a7e25c9d4b10
Revises: d94a6b1f3c58
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "a7e25c9d4b10"
down_revision: Union[str, Sequence[str], None] = "d94a6b1f3c58"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _reglas(metodos: str, manuales: str) -> None:
    for nombre, regla in (
        ("ck_pago_metodo", f"metodo IN ({metodos})"),
        ("ck_pago_manual_operacion", f"metodo NOT IN ({manuales}) OR operacion_id IS NOT NULL"),
        ("ck_pago_manual_pagado", f"metodo NOT IN ({manuales}, 'saldo') OR estado = 'pagado'"),
    ):
        op.drop_constraint(nombre, "pago", type_="check")
        op.create_check_constraint(nombre, "pago", regla)


def upgrade() -> None:
    op.add_column("restaurante", sa.Column("formas_pago", postgresql.JSONB(), server_default="{}", nullable=False))
    _reglas("'codi', 'efectivo', 'terminal', 'spei', 'saldo'", "'efectivo', 'terminal', 'spei'")
    op.create_table(
        "solicitud_cobro",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("restaurante_id", sa.UUID(), sa.ForeignKey("restaurante.id"), nullable=False),
        sa.Column("sesion_id", sa.UUID(), sa.ForeignKey("sesion_mesa.id"), nullable=False),
        sa.Column("comensal_id", sa.UUID(), sa.ForeignKey("comensal.id"), nullable=False),
        sa.Column("forma", sa.String(10), nullable=False),
        sa.Column("opcion", sa.String(20), nullable=False),
        sa.Column("personas", sa.Integer(), nullable=True),
        sa.Column("monto_centavos", sa.Integer(), nullable=True),
        sa.Column("propina_porcentaje", sa.Integer(), nullable=True),
        sa.Column("total_centavos", sa.Integer(), nullable=False),
        sa.Column("estado", sa.String(10), nullable=False),
        sa.Column("pago_id", sa.UUID(), sa.ForeignKey("pago.id"), nullable=True),
        sa.Column("creado_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("atendida_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("forma IN ('efectivo', 'tarjeta', 'wallet', 'spei')", name="ck_solicitud_forma"),
        sa.CheckConstraint("estado IN ('abierta', 'cobrada', 'cancelada')", name="ck_solicitud_estado"),
        sa.CheckConstraint("(estado = 'cobrada') = (pago_id IS NOT NULL)", name="ck_solicitud_pago"),
        sa.CheckConstraint("total_centavos > 0", name="ck_solicitud_total"),
    )
    op.create_index("ix_solicitud_cobro_sesion_id", "solicitud_cobro", ["sesion_id"])
    op.create_index("uq_solicitud_abierta", "solicitud_cobro", ["comensal_id"], unique=True, postgresql_where=sa.text("estado = 'abierta'"))


def downgrade() -> None:
    op.drop_table("solicitud_cobro")
    # Falla si ya hay transferencias registradas: borrar pagos no es una forma de regresar.
    _reglas("'codi', 'efectivo', 'terminal', 'saldo'", "'efectivo', 'terminal'")
    op.drop_column("restaurante", "formas_pago")

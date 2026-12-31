"""Reparto acordado: división de la mesa, propuestas para compartir y altas que no se duplican.

Solo agrega tablas y columnas con valor por omisión: no borra ni reescribe datos, y la versión
anterior de la app sigue funcionando mientras se despliega la nueva.

Revision ID: c41f7a92e6d3
Revises: 9b3e6d21c804
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "c41f7a92e6d3"
down_revision: Union[str, Sequence[str], None] = "9b3e6d21c804"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("restaurante", sa.Column("dividir_por_acuerdo", sa.Boolean(), server_default="true", nullable=False))
    op.add_column("porcion", sa.Column("retirada", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("item", sa.Column("cliente_item_id", sa.String(80), nullable=True))
    op.create_index("uq_item_cliente", "item", ["sesion_id", "cliente_item_id"], unique=True)

    op.create_table(
        "division",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("sesion_id", sa.UUID(), sa.ForeignKey("sesion_mesa.id"), nullable=False),
        sa.Column("personas", sa.Integer(), nullable=False),
        sa.Column("acordada_por", sa.UUID(), sa.ForeignKey("comensal.id"), nullable=True),
        sa.Column("creada_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("terminada_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("personas BETWEEN 1 AND 50", name="ck_division_personas"),
    )
    op.create_index("uq_division_activa", "division", ["sesion_id"], unique=True, postgresql_where=sa.text("terminada_en IS NULL"))
    op.add_column("pago", sa.Column("division_id", sa.UUID(), sa.ForeignKey("division.id", name="pago_division_id_fkey"), nullable=True))
    op.create_index("ix_pago_division", "pago", ["division_id"], postgresql_where=sa.text("division_id IS NOT NULL"))

    op.create_table(
        "propuesta_reparto",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("sesion_id", sa.UUID(), sa.ForeignKey("sesion_mesa.id"), nullable=False),
        sa.Column("item_id", sa.UUID(), sa.ForeignKey("item.id", ondelete="CASCADE"), nullable=False),
        sa.Column("propuesta_por", sa.UUID(), sa.ForeignKey("comensal.id"), nullable=False),
        sa.Column("participantes", postgresql.JSONB(), nullable=False),
        sa.Column("por_aceptar", postgresql.JSONB(), nullable=False),
        sa.Column("estado", sa.String(10), server_default="pendiente", nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resuelta_en", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("estado IN ('pendiente', 'aceptada', 'rechazada', 'retirada')", name="ck_propuesta_estado"),
    )
    op.create_index("uq_propuesta_pendiente", "propuesta_reparto", ["item_id"], unique=True, postgresql_where=sa.text("estado = 'pendiente'"))
    op.create_index("ix_propuesta_reparto_sesion_id", "propuesta_reparto", ["sesion_id"])


def downgrade() -> None:
    op.drop_table("propuesta_reparto")
    op.drop_index("ix_pago_division", table_name="pago")
    op.drop_column("pago", "division_id")
    op.drop_table("division")
    op.drop_index("uq_item_cliente", table_name="item")
    op.drop_column("item", "cliente_item_id")
    # Las porciones retiradas se quedan con monto 0: la versión anterior las muestra, pero no cobran nada.
    op.drop_column("porcion", "retirada")
    op.drop_column("restaurante", "dividir_por_acuerdo")

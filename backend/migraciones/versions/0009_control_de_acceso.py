"""Control de acceso: sesiones del personal, límite de intentos y ajustes de la mesa.

Solo agrega tablas y columnas. Los restaurantes que ya existen conservan su configuración: nadie
recibe un tope de platillos ni un código que no haya pedido. El personal sí tiene que volver a
entrar una vez, porque las cookies anteriores no corresponden a ninguna sesión guardada.

Revision ID: e5a80b3d17f9
Revises: c41f7a92e6d3
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "e5a80b3d17f9"
down_revision: Union[str, Sequence[str], None] = "c41f7a92e6d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "sesion_staff",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("staff_id", sa.UUID(), sa.ForeignKey("usuario_staff.id", ondelete="CASCADE"), nullable=False),
        sa.Column("creada_en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("vence_en", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sesion_staff_staff_id", "sesion_staff", ["staff_id"])
    op.create_table(
        "limite_intentos",
        sa.Column("clave", sa.String(64), primary_key=True),
        sa.Column("inicio", sa.DateTime(timezone=True), nullable=False),
        sa.Column("cuenta", sa.Integer(), nullable=False),
    )
    op.add_column("restaurante", sa.Column("max_unidades_ronda", sa.Integer(), nullable=True))
    op.add_column("sesion_mesa", sa.Column("codigo_fallos", sa.Integer(), server_default="0", nullable=False))
    op.add_column("sesion_mesa", sa.Column("codigo_fallos_desde", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("sesion_mesa", "codigo_fallos_desde")
    op.drop_column("sesion_mesa", "codigo_fallos")
    op.drop_column("restaurante", "max_unidades_ronda")
    op.drop_table("limite_intentos")
    op.drop_table("sesion_staff")

"""Mesa que se cobra sola: quién aceptó su parte y cuándo quedó pagada la mesa.

Revision ID: d94a6b1f3c58
Revises: c81f4d7e2a96
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "d94a6b1f3c58"
down_revision: Union[str, Sequence[str], None] = "c81f4d7e2a96"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("restaurante", sa.Column("mesa_autonoma", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("sesion_mesa", sa.Column("pagada_en", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "division_respuesta",
        sa.Column("division_id", sa.Uuid(), sa.ForeignKey("division.id"), primary_key=True),
        sa.Column("comensal_id", sa.Uuid(), sa.ForeignKey("comensal.id"), primary_key=True),
        sa.Column("personas", sa.Integer(), nullable=False),
        sa.Column("acepta", sa.Boolean(), nullable=False),
        sa.Column("en", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("division_respuesta")
    op.drop_column("sesion_mesa", "pagada_en")
    op.drop_column("restaurante", "mesa_autonoma")

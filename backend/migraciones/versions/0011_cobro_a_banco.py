"""Cobro por notificación al banco y miniaturas de las fotos.

Revision ID: b3c6e19a52d7
Revises: 7d2f0c9b48a1
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "b3c6e19a52d7"
down_revision: Union[str, Sequence[str], None] = "7d2f0c9b48a1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("restaurante", sa.Column("cobro_a_banco", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("pago", sa.Column("canal", sa.String(5), server_default="qr", nullable=False))
    op.create_check_constraint("ck_pago_canal", "pago", "canal IN ('qr', 'banco')")
    op.add_column("imagen", sa.Column("chica", sa.LargeBinary(), nullable=True))
    op.create_check_constraint("ck_imagen_chica", "imagen", "octet_length(chica) <= 204800")


def downgrade() -> None:
    op.drop_constraint("ck_imagen_chica", "imagen")
    op.drop_column("imagen", "chica")
    op.drop_constraint("ck_pago_canal", "pago")
    op.drop_column("pago", "canal")
    op.drop_column("restaurante", "cobro_a_banco")

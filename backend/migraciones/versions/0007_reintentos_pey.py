"""Reintentos del barrido con pey: turno de cada cobro, rechazos y llave rechazada.

Solo agrega columnas con valor por omisión, así que la versión anterior de la app sigue
funcionando mientras se despliega la nueva.

Revision ID: 9b3e6d21c804
Revises: 7c17ae170a7c
Create Date: 2026-12-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "9b3e6d21c804"
down_revision: Union[str, Sequence[str], None] = "7c17ae170a7c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("pago", sa.Column("consultas_rechazadas", sa.Integer(), server_default="0", nullable=False))
    op.add_column("pago", sa.Column("proximo_intento_en", sa.DateTime(timezone=True), nullable=True))
    op.add_column("restaurante", sa.Column("pey_llave_rechazada_en", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("restaurante", "pey_llave_rechazada_en")
    op.drop_column("pago", "proximo_intento_en")
    op.drop_column("pago", "consultas_rechazadas")

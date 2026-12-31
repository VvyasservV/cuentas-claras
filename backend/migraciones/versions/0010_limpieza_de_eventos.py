"""Índice para borrar los eventos viejos sin recorrer toda la tabla.

Revision ID: 7d2f0c9b48a1
Revises: e5a80b3d17f9
Create Date: 2026-12-30
"""

from typing import Sequence, Union

from alembic import op

revision: str = "7d2f0c9b48a1"
down_revision: Union[str, Sequence[str], None] = "e5a80b3d17f9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_evento_creado_en", "evento", ["creado_en"])


def downgrade() -> None:
    op.drop_index("ix_evento_creado_en", table_name="evento")

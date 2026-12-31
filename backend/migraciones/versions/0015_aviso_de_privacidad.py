"""Quién responde por los datos personales de cada restaurante.

Revision ID: b3f8d1620e5c
Revises: a7e25c9d4b10
Create Date: 2026-12-31
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "b3f8d1620e5c"
down_revision: Union[str, Sequence[str], None] = "a7e25c9d4b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("restaurante", sa.Column("privacidad", postgresql.JSONB(), server_default="{}", nullable=False))


def downgrade() -> None:
    op.drop_column("restaurante", "privacidad")

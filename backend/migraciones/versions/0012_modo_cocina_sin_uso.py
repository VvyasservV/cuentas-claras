"""El código deja de usar restaurante.modo_cocina.

Ningún flujo la leía. Aquí solo recibe un valor por omisión, para que la versión anterior siga
funcionando mientras se despliega. La columna se borra en una migración posterior.

Revision ID: c81f4d7e2a96
Revises: b3c6e19a52d7
Create Date: 2026-12-30
"""

from typing import Sequence, Union

from alembic import op

revision: str = "c81f4d7e2a96"
down_revision: Union[str, Sequence[str], None] = "b3c6e19a52d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column("restaurante", "modo_cocina", server_default="al_enviar")


def downgrade() -> None:
    op.alter_column("restaurante", "modo_cocina", server_default=None)

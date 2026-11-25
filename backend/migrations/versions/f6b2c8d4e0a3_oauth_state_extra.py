"""oauth_states extra (F5-T27)

Revision ID: f6b2c8d4e0a3
Revises: e5a1f7c3b9d2
Create Date: 2026-11-25 16:00:00.000000

Dados do pedido que a troca do código precisa e o retorno do relay não traz (Instagram: o tipo de
login escolhido no início). Pedidos antigos ficam com `{}`.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f6b2c8d4e0a3"
down_revision: str | Sequence[str] | None = "e5a1f7c3b9d2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("oauth_states") as batch:
        batch.add_column(
            sa.Column("extra", sa.JSON(), nullable=False, server_default=sa.text("'{}'"))
        )


def downgrade() -> None:
    with op.batch_alter_table("oauth_states") as batch:
        batch.drop_column("extra")

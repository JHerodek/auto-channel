"""timeline drafts: contador de revisão (bloqueio otimista do editor)

Revision ID: d41e8a5c7b92
Revises: 4c0f201a6880
Create Date: 2026-11-24 10:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d41e8a5c7b92"
down_revision: str | Sequence[str] | None = "4c0f201a6880"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("timeline_drafts") as batch_op:
        batch_op.add_column(sa.Column("revision", sa.Integer(), nullable=False, server_default="1"))


def downgrade() -> None:
    with op.batch_alter_table("timeline_drafts") as batch_op:
        batch_op.drop_column("revision")

"""publication quota_consumed_at (F5-T22)

Revision ID: e5a1f7c3b9d2
Revises: d41e8a5c7b92
Create Date: 2026-11-25 14:00:00.000000

Instante em que a publicação passou a ocupar a cota da conta. Antes a janela móvel de 24 h lia
`updated_at`, que é reescrito a cada `save_state` e fora do envio; a coluna é gravada uma vez.
Linhas antigas ficam nulas e a leitura usa `updated_at` como reserva (`coalesce`).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "e5a1f7c3b9d2"
down_revision: str | Sequence[str] | None = "d41e8a5c7b92"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("publications") as batch:
        batch.add_column(sa.Column("quota_consumed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("publications") as batch:
        batch.drop_column("quota_consumed_at")

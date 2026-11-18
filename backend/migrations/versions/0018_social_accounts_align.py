"""Alinha social_accounts ao MODELO-DADOS (F1-T23): external_account_id, handle,
oauth_client_credential_id, capabilities e quota.

No SQLite a renomeação e as colunas novas entram sem recriar a tabela: o RENAME COLUMN reescreve a
constraint de unicidade da 0017 sozinho. Pendência: a FK de oauth_client_credential_id para
credentials não entra aqui, porque o Alembic não adiciona FK em SQLite sem recriar a tabela.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | Sequence[str] | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("social_accounts", "external_id", new_column_name="external_account_id")
    op.add_column(
        "social_accounts",
        sa.Column("handle", sa.String(length=120), nullable=False, server_default=""),
    )
    op.add_column(
        "social_accounts", sa.Column("oauth_client_credential_id", sa.Uuid(), nullable=True)
    )
    op.add_column(
        "social_accounts", sa.Column("capabilities", sa.JSON(), nullable=False, server_default="{}")
    )
    op.add_column(
        "social_accounts", sa.Column("quota", sa.JSON(), nullable=False, server_default="{}")
    )


def downgrade() -> None:
    op.drop_column("social_accounts", "quota")
    op.drop_column("social_accounts", "capabilities")
    op.drop_column("social_accounts", "oauth_client_credential_id")
    op.drop_column("social_accounts", "handle")
    op.alter_column("social_accounts", "external_account_id", new_column_name="external_id")

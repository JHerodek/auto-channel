"""merge f4 backfill and f5 oauth state heads

Revision ID: 776d4c5cf4e4
Revises: e5a9c3b7d1f2, f6b2c8d4e0a3
Create Date: 2026-11-25 15:49:16.923294

Junta duas linhas que nasceram em paralelo a partir de `d41e8a5c7b92`: o backfill de
`publications.published_at` (F4) e a cadeia da F5 (`quota_consumed_at` e `oauth_states.extra`).
Não altera o schema.
"""

from collections.abc import Sequence

revision: str = "776d4c5cf4e4"
down_revision: str | Sequence[str] | None = ("e5a9c3b7d1f2", "f6b2c8d4e0a3")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Sem mudança de schema: só junta as cabeças."""


def downgrade() -> None:
    """Sem mudança de schema."""

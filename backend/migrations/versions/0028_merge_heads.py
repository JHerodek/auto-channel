"""merge: duas cabeças de migração (analytics F4 e comentários F3)

A `main` tinha duas migrações com revisão `0026` (analytics e comentários). A de analytics
passa a `0026a`, e esta migração vazia junta as duas cabeças. Não altera o schema.

Revision ID: 0028
Revises: 0026a, 1fe308662352
"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "0028"
down_revision: str | Sequence[str] | None = ("0026a", "1fe308662352")
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Sem mudança de schema: só junta as cabeças."""


def downgrade() -> None:
    """Sem mudança de schema."""

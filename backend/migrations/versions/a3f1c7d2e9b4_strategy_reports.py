"""strategy_reports

Revision ID: a3f1c7d2e9b4
Revises: 2417148b3f1a
Create Date: 2026-11-24 12:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a3f1c7d2e9b4"
down_revision: str | Sequence[str] | None = "2417148b3f1a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "strategy_reports",
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("period", sa.String(length=32), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("model", sa.String(length=80), nullable=False),
        sa.Column("applied", sa.Boolean(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_strategy_reports_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_strategy_reports")),
    )
    with op.batch_alter_table("strategy_reports", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_strategy_reports_project_id"), ["project_id"], unique=False
        )
        batch_op.create_index(
            "ix_strategy_reports_project_kind", ["project_id", "kind"], unique=False
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("strategy_reports", schema=None) as batch_op:
        batch_op.drop_index("ix_strategy_reports_project_kind")
        batch_op.drop_index(batch_op.f("ix_strategy_reports_project_id"))

    op.drop_table("strategy_reports")

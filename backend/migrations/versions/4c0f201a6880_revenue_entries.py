"""revenue_entries (F4-T10)

Revision ID: 4c0f201a6880
Revises: b7e2d9a4c1f0
Create Date: 2026-11-24 18:26:22.267766

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "4c0f201a6880"
down_revision: str | Sequence[str] | None = "b7e2d9a4c1f0"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "revenue_entries",
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("stream", sa.String(length=32), nullable=False),
        sa.Column("platform", sa.String(length=20), nullable=True),
        sa.Column("publication_id", sa.Uuid(), nullable=True),
        sa.Column("monetization_link_id", sa.Uuid(), nullable=True),
        sa.Column("occurred_on", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=4), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("amount_usd", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("fx_rate", sa.Numeric(precision=14, scale=4), nullable=True),
        sa.Column("is_estimated", sa.Boolean(), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["monetization_link_id"],
            ["monetization_links.id"],
            name=op.f("fk_revenue_entries_monetization_link_id_monetization_links"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name=op.f("fk_revenue_entries_project_id_projects"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["publication_id"],
            ["publications.id"],
            name=op.f("fk_revenue_entries_publication_id_publications"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_revenue_entries")),
        sa.UniqueConstraint(
            "project_id",
            "source",
            "stream",
            "occurred_on",
            "publication_id",
            name="uq_revenue_entries_natural_key",
        ),
    )
    with op.batch_alter_table("revenue_entries", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_revenue_entries_project_id"), ["project_id"], unique=False
        )
        batch_op.create_index(
            "ix_revenue_entries_project_occurred", ["project_id", "occurred_on"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_revenue_entries_publication_id"), ["publication_id"], unique=False
        )


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table("revenue_entries", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_revenue_entries_publication_id"))
        batch_op.drop_index("ix_revenue_entries_project_occurred")
        batch_op.drop_index(batch_op.f("ix_revenue_entries_project_id"))
    op.drop_table("revenue_entries")

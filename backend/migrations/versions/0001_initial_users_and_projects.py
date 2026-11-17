"""initial users and projects

Revision ID: 0001
Revises:
Create Date: 2026-11-17 14:12:36.360389

"""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "projects",
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("slug", sa.String(length=120), nullable=False),
        sa.Column("niche", sa.String(length=120), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("language", sa.String(length=10), server_default="pt-BR", nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("audience", sa.Text(), nullable=True),
        sa.Column("tone_of_voice", sa.Text(), nullable=True),
        sa.Column("accent_color", sa.String(length=16), nullable=True),
        sa.Column("automation_level", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "active", "paused", "archived", name="projectstatus", native_enum=False, length=16
            ),
            server_default="active",
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "automation_level BETWEEN 0 AND 3", name=op.f("ck_projects_automation_level_range")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
        sa.UniqueConstraint("slug", name=op.f("uq_projects_slug")),
    )
    op.create_table(
        "users",
        sa.Column("singleton", sa.Boolean(), server_default=sa.text("1"), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("theme", sa.String(length=10), server_default="system", nullable=False),
        sa.Column("locale", sa.String(length=10), server_default="pt-BR", nullable=False),
        sa.Column("login_enabled", sa.Boolean(), server_default=sa.text("0"), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=True),
        sa.Column("recovery_code_hash", sa.String(length=255), nullable=True),
        sa.Column("auto_lock_minutes", sa.SmallInteger(), server_default="30", nullable=False),
        sa.Column("failed_attempts", sa.SmallInteger(), server_default="0", nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("password_changed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tour_completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("help_seen", sa.JSON(), nullable=False),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("singleton = 1", name=op.f("ck_users_singleton_true")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
        sa.UniqueConstraint("singleton", name="uq_users_singleton"),
    )

    # Linha única de `users` (usuário local, ADR-012).
    users_table = sa.table(
        "users",
        sa.column("id", sa.Uuid()),
        sa.column("singleton", sa.Boolean()),
        sa.column("name", sa.String()),
        sa.column("theme", sa.String()),
        sa.column("locale", sa.String()),
        sa.column("login_enabled", sa.Boolean()),
        sa.column("auto_lock_minutes", sa.SmallInteger()),
        sa.column("failed_attempts", sa.SmallInteger()),
        sa.column("help_seen", sa.JSON()),
        sa.column("created_at", sa.DateTime(timezone=True)),
        sa.column("updated_at", sa.DateTime(timezone=True)),
    )
    now = datetime.now(UTC)
    op.bulk_insert(
        users_table,
        [
            {
                "id": uuid.uuid4(),
                "singleton": True,
                "name": "Usuário",
                "theme": "system",
                "locale": "pt-BR",
                "login_enabled": False,
                "auto_lock_minutes": 30,
                "failed_attempts": 0,
                "help_seen": [],
                "created_at": now,
                "updated_at": now,
            }
        ],
    )


def downgrade() -> None:
    op.drop_table("users")
    op.drop_table("projects")

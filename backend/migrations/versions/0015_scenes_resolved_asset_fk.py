"""FK de scenes.resolved_asset_id para assets (pendente desde a T06; feita na T11).

Em modo batch: o SQLite não altera constraint existente sem recriar a tabela.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK_NAME = "fk_scenes_resolved_asset_id_assets"


def upgrade() -> None:
    with op.batch_alter_table("scenes", schema=None) as batch_op:
        batch_op.create_foreign_key(
            FK_NAME, "assets", ["resolved_asset_id"], ["id"], ondelete="SET NULL"
        )


def downgrade() -> None:
    with op.batch_alter_table("scenes", schema=None) as batch_op:
        batch_op.drop_constraint(FK_NAME, type_="foreignkey")

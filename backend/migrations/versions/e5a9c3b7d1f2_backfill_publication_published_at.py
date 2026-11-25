"""backfill de publications.published_at (F4-T01)

Publicações `uploaded`/`scheduled_remote` criadas antes da migração 2417148b3f1a ficaram com
`published_at` nulo e nunca receberam analytics. O backfill usa a melhor aproximação que o banco
tem: `scheduled_at` (quando o vídeo foi agendado no YouTube) e, na falta dele, `updated_at`
(o fim do envio).

`private_unaudited` NÃO é promovido aqui: o vídeo continua privado até a auditoria da rede, não há
vídeo no ar para medir, e `published_at` só deve ser gravado quando a publicação sair de
`private_unaudited` de fato (nenhuma promoção automática foi inventada). Essas linhas ficam fora
da coleta e o `analytics.schedule` as conta em `skipped.no_published_at`.

Revision ID: e5a9c3b7d1f2
Revises: d41e8a5c7b92
Create Date: 2026-11-25 10:00:00.000000

"""

from collections.abc import Sequence

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e5a9c3b7d1f2"
down_revision: str | Sequence[str] | None = "d41e8a5c7b92"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        UPDATE publications
        SET published_at = COALESCE(
            CASE WHEN status = 'scheduled_remote' THEN scheduled_at END, updated_at
        )
        WHERE published_at IS NULL
          AND status IN ('uploaded', 'scheduled_remote')
          AND external_id IS NOT NULL
        """
    )


def downgrade() -> None:
    # Dados preenchidos não são distinguíveis dos reais: nada a desfazer.
    pass

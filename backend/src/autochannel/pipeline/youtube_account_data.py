"""Exclusão dos dados de analytics e receita de uma conta do YouTube ao desconectá-la.

Apaga o que o coletor gravou para a conta: `analytics_snapshots` das publicações dela e os
lançamentos automáticos (`youtube_api`, `studio_csv`) ligados a essas publicações. A receita do
canal (sem publicação) só é apagada quando a conta é a última conta do YouTube conectada do
projeto: `revenue_entries` não guarda a conta de origem, então com mais de uma conta ela não é
atribuível a uma só. Lançamentos manuais e dados de outras contas nunca são apagados.
"""

import uuid
from dataclasses import dataclass
from typing import Any, cast

from sqlalchemy import delete, func, or_, select
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.publication import Publication
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.social_account import SocialAccount

PLATFORM = "youtube"
DISCONNECTED = "disconnected"
AUTOMATIC_REVENUE_SOURCES = ("youtube_api", "studio_csv")


@dataclass(frozen=True)
class PurgeResult:
    snapshots: int
    revenue_entries: int
    channel_revenue_purged: bool


async def purge_account_data(
    session: AsyncSession, *, project_id: uuid.UUID, account_id: uuid.UUID
) -> PurgeResult:
    """Apaga os dados da conta na transação atual.

    Chamar depois de a conta já estar marcada como desconectada (com flush), para que a contagem
    das contas restantes não inclua a que sai.
    """
    remaining = await session.scalar(
        select(func.count())
        .select_from(SocialAccount)
        .where(
            SocialAccount.project_id == project_id,
            SocialAccount.platform == PLATFORM,
            SocialAccount.status != DISCONNECTED,
            SocialAccount.id != account_id,
        )
    )
    last_account = int(remaining or 0) == 0
    own_publications = select(Publication.id).where(
        Publication.project_id == project_id,
        Publication.social_account_id == account_id,
    )
    snapshots = cast(
        CursorResult[Any],
        await session.execute(
            delete(AnalyticsSnapshot).where(
                AnalyticsSnapshot.project_id == project_id,
                AnalyticsSnapshot.publication_id.in_(own_publications),
            )
        ),
    )
    owned_revenue: ColumnElement[bool] = RevenueEntry.publication_id.in_(own_publications)
    if last_account:
        owned_revenue = or_(owned_revenue, RevenueEntry.publication_id.is_(None))
    revenue = cast(
        CursorResult[Any],
        await session.execute(
            delete(RevenueEntry).where(
                RevenueEntry.project_id == project_id,
                RevenueEntry.source.in_(AUTOMATIC_REVENUE_SOURCES),
                owned_revenue,
            )
        ),
    )
    return PurgeResult(
        snapshots=int(snapshots.rowcount),
        revenue_entries=int(revenue.rowcount),
        channel_revenue_purged=last_account,
    )

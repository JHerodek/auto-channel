"""Exclusão dos dados de analytics e receita de uma conta do YouTube (desconexão ou revogação).

Apaga o que o coletor gravou para a conta: `analytics_snapshots` das publicações dela, os
lançamentos automáticos (`youtube_api`, `studio_csv`) ligados a essas publicações e os
`strategy_reports` de `retention_insights` dessas publicações. A receita do canal (sem
publicação) e os relatórios de monetização (por projeto) só são apagados quando a conta é a
última conta do YouTube conectada do projeto: não guardam a conta de origem, então com mais de
uma conta não são atribuíveis a uma só. Lançamentos manuais e dados de outras contas nunca são
apagados.

Na revogação (`invalid_grant`) a purga roda com `include_user_imports=False`: o CSV do Studio é
dado do usuário (não veio da API do Google) e fica.

Pendente (política do Google, conferir online): expiração automática de 30 dias.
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
from autochannel.db.models.strategy_report import StrategyReport

PLATFORM = "youtube"
DISCONNECTED = "disconnected"
AUTOMATIC_REVENUE_SOURCES = ("youtube_api", "studio_csv")
API_REVENUE_SOURCES = ("youtube_api",)
INSIGHTS_KIND = "retention_insights"
MONETIZATION_KIND = "monetization"


@dataclass(frozen=True)
class PurgeResult:
    snapshots: int
    revenue_entries: int
    channel_revenue_purged: bool
    strategy_reports: int = 0


async def purge_account_data(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    account_id: uuid.UUID,
    include_user_imports: bool = True,
) -> PurgeResult:
    """Apaga os dados da conta na transação atual.

    Chamar depois de a conta já estar marcada como desconectada (com flush), para que a contagem
    das contas restantes não inclua a que sai. Com `include_user_imports=False` o CSV do Studio
    (`studio_csv`) é preservado.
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
                RevenueEntry.source.in_(
                    AUTOMATIC_REVENUE_SOURCES if include_user_imports else API_REVENUE_SOURCES
                ),
                owned_revenue,
            )
        ),
    )
    reports = await _purge_reports(
        session, project_id=project_id, account_id=account_id, last_account=last_account
    )
    return PurgeResult(
        snapshots=int(snapshots.rowcount),
        revenue_entries=int(revenue.rowcount),
        channel_revenue_purged=last_account,
        strategy_reports=reports,
    )


async def _purge_reports(
    session: AsyncSession, *, project_id: uuid.UUID, account_id: uuid.UUID, last_account: bool
) -> int:
    """Insights de retenção das publicações da conta; monetização só se for a última conta."""
    own_ids = {
        str(pub_id)
        for pub_id in await session.scalars(
            select(Publication.id).where(
                Publication.project_id == project_id,
                Publication.social_account_id == account_id,
            )
        )
    }
    reports = (
        await session.scalars(
            select(StrategyReport).where(
                StrategyReport.project_id == project_id,
                StrategyReport.kind.in_((INSIGHTS_KIND, MONETIZATION_KIND)),
            )
        )
    ).all()
    removed = 0
    for report in reports:
        if report.kind == INSIGHTS_KIND:
            mine = str((report.content or {}).get("publication_id", "")) in own_ids
        else:
            mine = last_account
        if mine:
            await session.delete(report)
            removed += 1
    await session.flush()
    return removed

"""Leituras do painel de receita (F4-T13, passo 2): só consultas e composição.

As contas ficam em `revenue_metrics` (puras). Aqui entram o banco, a escolha da receita efetiva
(`pick_effective`, via `effective_lines`), o custo (`usage/service.daily_cost_usd`), as
visualizações do Analytics (`analytics_read`) e o estado de monetização do dia.
"""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.publication import Publication
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.pipeline import analytics_read as analytics
from autochannel.pipeline import revenue_metrics as metrics
from autochannel.pipeline.revenue import MONETIZATION_KIND
from autochannel.usage.service import daily_cost_usd

ZERO = Decimal(0)


@dataclass(frozen=True)
class PeriodSummary:
    revenue_usd: Decimal
    estimated_usd: Decimal
    cost_usd: Decimal
    margin_usd: Decimal
    rpm: Decimal | None
    cpm: Decimal | None
    views: int
    videos_published: int
    revenue_per_video_usd: Decimal | None
    unconverted_count: int


async def load_lines(
    session: AsyncSession, project_id: uuid.UUID, start: date, end: date
) -> tuple[list[metrics.Line], int]:
    """Receita efetiva do período e quantas linhas ficaram sem valor em USD."""
    rows = (
        await session.scalars(
            select(RevenueEntry).where(
                RevenueEntry.project_id == project_id,
                RevenueEntry.occurred_on >= start,
                RevenueEntry.occurred_on <= end,
            )
        )
    ).all()
    return metrics.effective_lines(rows)


async def period_costs(
    session: AsyncSession, project_id: uuid.UUID, start: date, end: date
) -> dict[date, Decimal]:
    return await daily_cost_usd(session, project_id, start, end)


async def monetized(session: AsyncSession, project_id: uuid.UUID) -> bool:
    """Estado da última coleta (`revenue.collect`). Sem coleta ainda, considera monetizado."""
    report = await session.scalar(
        select(StrategyReport)
        .where(
            StrategyReport.project_id == project_id,
            StrategyReport.kind == MONETIZATION_KIND,
        )
        .order_by(StrategyReport.period.desc())
        .limit(1)
    )
    if report is None:
        return True
    return bool((report.content or {}).get("monetized", True))


async def views_in_period(
    session: AsyncSession, project_id: uuid.UUID, start: date, end: date
) -> int:
    """Visualizações dos vídeos publicados no período (janela do Analytics)."""
    rows = await analytics.latest_snapshots(session, project_id, start, end)
    return int(analytics.summarize(rows)["views"])


async def videos_published(
    session: AsyncSession, project_id: uuid.UUID, start: date, end: date
) -> int:
    lower, upper = analytics.period_bounds(start, end)
    count = await session.scalar(
        select(func.count(Publication.id)).where(
            Publication.project_id == project_id,
            Publication.published_at >= lower,
            Publication.published_at < upper,
        )
    )
    return int(count or 0)


async def views_by_publication(
    session: AsyncSession, project_id: uuid.UUID, publication_ids: set[uuid.UUID]
) -> dict[uuid.UUID, int]:
    """Visualizações do snapshot mais recente de cada vídeo (qualquer data de publicação)."""
    if not publication_ids:
        return {}
    rows = (
        await session.scalars(
            select(AnalyticsSnapshot).where(
                AnalyticsSnapshot.project_id == project_id,
                AnalyticsSnapshot.publication_id.in_(publication_ids),
            )
        )
    ).all()
    latest: dict[uuid.UUID, AnalyticsSnapshot] = {}
    for snapshot in rows:
        current = latest.get(snapshot.publication_id)
        if current is None or snapshot.captured_at > current.captured_at:
            latest[snapshot.publication_id] = snapshot
    return {publication_id: snap.views for publication_id, snap in latest.items()}


async def publication_labels(
    session: AsyncSession, project_id: uuid.UUID, publication_ids: set[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """Rótulo do vídeo: o id externo do YouTube, como nas telas de Analytics."""
    if not publication_ids:
        return {}
    rows = await session.execute(
        select(Publication.id, Publication.external_id).where(
            Publication.project_id == project_id, Publication.id.in_(publication_ids)
        )
    )
    return {pid: external or str(pid) for pid, external in rows.all()}


async def period_summary(
    session: AsyncSession, project_id: uuid.UUID, start: date, end: date
) -> PeriodSummary:
    lines, unconverted = await load_lines(session, project_id, start, end)
    costs = await period_costs(session, project_id, start, end)
    revenue = metrics.total_usd(lines)
    cost = metrics.money(sum(costs.values(), ZERO))
    views = await views_in_period(session, project_id, start, end)
    published = await videos_published(session, project_id, start, end)
    per_video = metrics.per_video(revenue, published)
    return PeriodSummary(
        revenue_usd=revenue,
        estimated_usd=metrics.estimated_usd(lines),
        cost_usd=cost,
        margin_usd=metrics.margin(revenue, cost),
        rpm=metrics.rpm(revenue, views),
        cpm=metrics.cpm_of(lines),
        views=views,
        videos_published=published,
        revenue_per_video_usd=per_video,
        unconverted_count=unconverted,
    )

"""Painel de receita, leitura (F4-T13, passo 2): resumo, série por fonte, mensal e por vídeo.

`/projects/{project_id}/revenue/summary|series|monthly|by-video`. Todos filtrados pelo projeto.
Valores em dinheiro saem como `Decimal` (string no JSON), nunca `float`. Os valores do YouTube
são **estimativas**: `estimated_share_pct` diz qual fatia da receita ainda é estimada.
Sem `from`/`to`, o período é o mês corrente no fuso do projeto (`monthly`: 12 meses).
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.project import Project
from autochannel.domain.errors import DomainError
from autochannel.jobs.registry import today_in
from autochannel.pipeline import revenue_metrics as metrics
from autochannel.pipeline import revenue_read as read

router = APIRouter(prefix="/projects/{project_id}/revenue", tags=["revenue"])

MAX_RANGE_DAYS = 400
MONTHLY_MONTHS = 12
OTHER_LABEL = "Canal (sem vídeo)"

FromQuery = Annotated[date | None, Query(alias="from")]
ToQuery = Annotated[date | None, Query(alias="to")]


class RevenueSummaryOut(BaseModel):
    start: date
    end: date
    revenue_usd: Decimal
    estimated_usd: Decimal
    estimated_share_pct: Decimal | None
    cost_usd: Decimal
    margin_usd: Decimal
    margin_pct: Decimal | None
    rpm: Decimal | None
    cpm_avg: Decimal | None
    views: int
    videos_published: int
    revenue_per_video_usd: Decimal | None
    monetized: bool
    unconverted_count: int


class RevenueSeriesDayOut(BaseModel):
    day: date
    total_usd: Decimal
    values: dict[str, Decimal]


class RevenueSeriesOut(BaseModel):
    group: Literal["source", "stream"]
    keys: list[str]
    days: list[RevenueSeriesDayOut]


class RevenueMonthOut(BaseModel):
    month: str
    revenue_usd: Decimal
    cost_usd: Decimal
    margin_usd: Decimal


class RevenueMonthlyOut(BaseModel):
    months: list[RevenueMonthOut]


class RevenueVideoRowOut(BaseModel):
    publication_id: uuid.UUID | None
    label: str
    revenue_usd: Decimal
    views: int
    rpm: Decimal | None


class RevenueByVideoOut(BaseModel):
    items: list[RevenueVideoRowOut]


async def _today(session: AsyncSession, project_id: uuid.UUID) -> date:
    project = await session.get(Project, project_id)
    timezone = project.timezone if project is not None else "UTC"
    return today_in(timezone, utcnow())


def _check_range(start: date, end: date) -> None:
    if start > end:
        raise DomainError(code="revenue.bad_range", title="Período inválido", status=422)
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise DomainError(code="revenue.range_too_long", title="Período longo demais", status=422)


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _months_back(day: date, months: int) -> date:
    """Primeiro dia do mês que está `months` meses antes do mês de `day`."""
    index = day.year * 12 + (day.month - 1) - months
    return date(index // 12, index % 12 + 1, 1)


async def _period(
    session: AsyncSession,
    project_id: uuid.UUID,
    start: date | None,
    end: date | None,
) -> tuple[date, date]:
    today = await _today(session, project_id)
    end_day = end or today
    start_day = start or _month_start(end_day)
    _check_range(start_day, end_day)
    return start_day, end_day


@router.get("/summary", response_model=RevenueSummaryOut)
async def revenue_summary(
    context: ProjectContextDep,
    session: SessionDep,
    start: FromQuery = None,
    end: ToQuery = None,
) -> RevenueSummaryOut:
    start_day, end_day = await _period(session, context.project_id, start, end)
    period = await read.period_summary(session, context.project_id, start_day, end_day)
    monetized = await read.monetized(session, context.project_id)
    return RevenueSummaryOut(
        start=start_day,
        end=end_day,
        revenue_usd=period.revenue_usd,
        estimated_usd=period.estimated_usd,
        estimated_share_pct=metrics.share_pct(period.estimated_usd, period.revenue_usd),
        cost_usd=period.cost_usd,
        margin_usd=period.margin_usd,
        margin_pct=metrics.margin_pct(period.revenue_usd, period.margin_usd),
        rpm=period.rpm,
        cpm_avg=period.cpm,
        views=period.views,
        videos_published=period.videos_published,
        revenue_per_video_usd=period.revenue_per_video_usd,
        monetized=monetized,
        unconverted_count=period.unconverted_count,
    )


@router.get("/series", response_model=RevenueSeriesOut)
async def revenue_series(
    context: ProjectContextDep,
    session: SessionDep,
    start: FromQuery = None,
    end: ToQuery = None,
    group: Annotated[Literal["source", "stream"], Query()] = "source",
) -> RevenueSeriesOut:
    start_day, end_day = await _period(session, context.project_id, start, end)
    lines, _ = await read.load_lines(session, context.project_id, start_day, end_day)
    by_day = metrics.daily_series(lines, group)
    keys = sorted({key for values in by_day.values() for key in values})
    days = [
        RevenueSeriesDayOut(
            day=day,
            total_usd=metrics.money(sum(values.values(), Decimal(0))),
            values=values,
        )
        for day, values in by_day.items()
    ]
    return RevenueSeriesOut(group=group, keys=keys, days=days)


@router.get("/monthly", response_model=RevenueMonthlyOut)
async def revenue_monthly(
    context: ProjectContextDep,
    session: SessionDep,
    start: FromQuery = None,
    end: ToQuery = None,
) -> RevenueMonthlyOut:
    today = await _today(session, context.project_id)
    end_day = end or today
    start_day = start or _months_back(end_day, MONTHLY_MONTHS - 1)
    _check_range(start_day, end_day)
    lines, _ = await read.load_lines(session, context.project_id, start_day, end_day)
    costs = await read.period_costs(session, context.project_id, start_day, end_day)
    rows = metrics.monthly_rows(lines, costs)
    return RevenueMonthlyOut(
        months=[
            RevenueMonthOut(
                month=row.month,
                revenue_usd=row.revenue_usd,
                cost_usd=row.cost_usd,
                margin_usd=row.margin_usd,
            )
            for row in rows
        ]
    )


@router.get("/by-video", response_model=RevenueByVideoOut)
async def revenue_by_video(
    context: ProjectContextDep,
    session: SessionDep,
    start: FromQuery = None,
    end: ToQuery = None,
) -> RevenueByVideoOut:
    start_day, end_day = await _period(session, context.project_id, start, end)
    lines, _ = await read.load_lines(session, context.project_id, start_day, end_day)
    video_ids = {line.publication_id for line in lines if line.publication_id is not None}
    views = await read.views_by_publication(session, context.project_id, video_ids)
    labels = await read.publication_labels(session, context.project_id, video_ids)
    items = [
        RevenueVideoRowOut(
            publication_id=row.publication_id,
            label=OTHER_LABEL if row.publication_id is None else labels.get(row.publication_id, ""),
            revenue_usd=row.revenue_usd,
            views=row.views,
            rpm=row.rpm,
        )
        for row in metrics.video_rows(lines, views)
    ]
    return RevenueByVideoOut(items=items)

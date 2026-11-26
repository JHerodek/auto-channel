"""Visão Geral global (F4-T08): projetos, custos, cotas, disco e alertas da instalação.

Não tem regra própria: agrega os serviços que já existem (gasto e teto de orçamento, cota diária
do YouTube, uso de disco e snapshots de analytics). Os únicos agrupamentos feitos aqui são
contagens simples por projeto (produções, contas e jobs).
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContext, SessionDep
from autochannel.api.usage.router import usage_summary
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.production import ProductionStatus as S
from autochannel.domain.timezones import local_date
from autochannel.jobs.registry import today_in
from autochannel.pipeline import analytics_read as read
from autochannel.pipeline import revenue_metrics as revenue_math
from autochannel.pipeline import revenue_read
from autochannel.publishers.quota import YOUTUBE, next_reset, used_today
from autochannel.storage.usage import disk_usage
from autochannel.usage.budget import check_budget
from autochannel.usage.service import spent_usd

router = APIRouter(prefix="/overview", tags=["overview"])

REVIEW_STATUSES = (S.SCRIPT_REVIEW, S.STORYBOARD_REVIEW, S.REVIEW)
DISK_ALERT_STATES = ("alert", "full")
VIEWS_WINDOW_DAYS = 28
DEAD_JOB_WINDOW = timedelta(hours=24)
MONEY_SCALE = Decimal("0.0001")

AlertKind = Literal["budget_alert", "quota_exhausted", "disk_alert", "token_revoked", "job_dead"]


class ProjectRefOut(BaseModel):
    id: str
    slug: str
    name: str
    accent_color: str | None


class ProjectCardOut(BaseModel):
    project: ProjectRefOut
    productions_by_status: dict[str, int]
    pending_approvals: int
    spent_month_usd: Decimal
    budget_pct: float | None
    views_28d: int
    revenue_month_usd: Decimal


class QuotaOut(BaseModel):
    youtube_used: int
    youtube_limit: int
    next_reset_at: datetime


class DiskOut(BaseModel):
    total_bytes: int
    quota_bytes: int
    percent: float
    state: str


class AlertOut(BaseModel):
    kind: AlertKind
    project_id: str | None = None
    project_name: str | None = None
    project_slug: str | None = None
    platform: str | None = None
    pct: float | None = None
    count: int | None = None


class OverviewRevenueOut(BaseModel):
    """Receita estimada do mês somada entre os projetos (F4-T13); estimativa, em USD."""

    revenue_usd: Decimal
    cost_usd: Decimal
    margin_usd: Decimal
    margin_pct: Decimal | None


class OverviewOut(BaseModel):
    projects: list[ProjectCardOut]
    quota: QuotaOut
    disk: DiskOut
    alerts: list[AlertOut]
    revenue_month: OverviewRevenueOut


async def _month_revenue(
    session: AsyncSession, project: Project, now: datetime
) -> tuple[Decimal, Decimal]:
    """Receita e custo do mês corrente do projeto, no fuso dele (F4-T13)."""
    today = today_in(project.timezone, now)
    start = today.replace(day=1)
    lines, _ = await revenue_read.load_lines(session, project.id, start, today)
    costs = await revenue_read.period_costs(session, project.id, start, today)
    revenue = revenue_math.total_usd(lines)
    cost = revenue_math.money(sum(costs.values(), Decimal(0)))
    return revenue, cost


@router.get("", response_model=OverviewOut)
async def get_overview(session: SessionDep) -> OverviewOut:
    now = utcnow()
    today = now.date()
    projects = list((await session.execute(select(Project).order_by(Project.name))).scalars())
    names = {project.id: project.name for project in projects}
    slugs = {project.id: project.slug for project in projects}

    status_rows = await session.execute(
        select(Production.project_id, Production.status, func.count()).group_by(
            Production.project_id, Production.status
        )
    )
    statuses: dict[object, dict[str, int]] = {}
    for project_id, status, count in status_rows.all():
        statuses.setdefault(project_id, {})[str(status)] = int(count)

    cards: list[ProjectCardOut] = []
    alerts: list[AlertOut] = []
    revenue_total = Decimal(0)
    cost_total = Decimal(0)
    for project in projects:
        context = ProjectContext(
            project_id=project.id, slug=project.slug, timezone=project.timezone
        )
        summary = await usage_summary(context, session)
        spent_month = await spent_usd(session, project.id, None, today.replace(day=1))
        # Teto do projeto inteiro: `provider=""` só casa com orçamentos sem provedor.
        decision = await check_budget(session, project.id, "", Decimal(0), today=today)
        local_today = local_date(now, project.timezone)
        snapshots = await read.latest_snapshots(
            session,
            project.id,
            local_today - timedelta(days=VIEWS_WINDOW_DAYS - 1),
            local_today,
            tz=project.timezone,
            window=read.SUMMARY_WINDOW,
        )
        by_status = statuses.get(project.id, {})
        revenue_usd, revenue_cost = await _month_revenue(session, project, now)
        revenue_total += revenue_usd
        cost_total += revenue_cost
        cards.append(
            ProjectCardOut(
                project=ProjectRefOut(
                    id=str(project.id),
                    slug=project.slug,
                    name=project.name,
                    accent_color=project.accent_color,
                ),
                productions_by_status=by_status,
                pending_approvals=sum(by_status.get(str(s), 0) for s in REVIEW_STATUSES),
                spent_month_usd=spent_month.quantize(MONEY_SCALE),
                budget_pct=summary.project_pct_used,
                views_28d=int(read.summarize(snapshots)["views"]),
                revenue_month_usd=revenue_usd,
            )
        )
        if decision.alert:
            alerts.append(
                AlertOut(
                    kind="budget_alert",
                    project_id=str(project.id),
                    project_name=project.name,
                    project_slug=project.slug,
                    pct=decision.pct_used,
                )
            )

    revoked = await session.execute(
        select(SocialAccount.project_id, SocialAccount.platform).where(
            SocialAccount.status == "revoked"
        )
    )
    for project_id, platform in revoked.all():
        alerts.append(
            AlertOut(
                kind="token_revoked",
                project_id=str(project_id),
                project_name=names.get(project_id),
                project_slug=slugs.get(project_id),
                platform=platform,
            )
        )

    dead = await session.execute(
        select(Job.project_id, func.count())
        .where(Job.status == "dead", Job.updated_at >= now - DEAD_JOB_WINDOW)
        .group_by(Job.project_id)
    )
    for dead_project_id, count in dead.all():
        if dead_project_id is None:
            continue
        alerts.append(
            AlertOut(
                kind="job_dead",
                project_id=str(dead_project_id),
                project_name=names.get(dead_project_id),
                project_slug=slugs.get(dead_project_id),
                count=int(count),
            )
        )

    youtube_used = await used_today(session, YOUTUBE, now)
    if youtube_used >= YOUTUBE.daily_limit:
        alerts.append(AlertOut(kind="quota_exhausted", platform=YOUTUBE.platform))

    disk = await disk_usage(session)
    if disk.state in DISK_ALERT_STATES:
        alerts.append(AlertOut(kind="disk_alert", pct=disk.percent))

    margin_total = revenue_math.margin(revenue_total, cost_total)
    return OverviewOut(
        projects=cards,
        quota=QuotaOut(
            youtube_used=youtube_used,
            youtube_limit=YOUTUBE.daily_limit,
            next_reset_at=next_reset(YOUTUBE, now),
        ),
        disk=DiskOut(
            total_bytes=disk.total_bytes,
            quota_bytes=disk.quota_bytes,
            percent=disk.percent,
            state=disk.state,
        ),
        alerts=alerts,
        revenue_month=OverviewRevenueOut(
            revenue_usd=revenue_total,
            cost_usd=cost_total,
            margin_usd=margin_total,
            margin_pct=revenue_math.margin_pct(revenue_total, margin_total),
        ),
    )

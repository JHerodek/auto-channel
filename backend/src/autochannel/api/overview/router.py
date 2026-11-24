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

from autochannel.api.deps import ProjectContext, SessionDep
from autochannel.api.usage.router import usage_summary
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.production import ProductionStatus as S
from autochannel.pipeline import analytics_read as read
from autochannel.publishers.quota import YOUTUBE, next_reset, used_today
from autochannel.storage.usage import disk_usage
from autochannel.usage.budget import check_budget

router = APIRouter(prefix="/overview", tags=["overview"])

REVIEW_STATUSES = (S.SCRIPT_REVIEW, S.STORYBOARD_REVIEW, S.REVIEW)
DISK_ALERT_STATES = ("alert", "full")
VIEWS_WINDOW_DAYS = 28
DEAD_JOB_WINDOW = timedelta(hours=24)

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
    spent_month_usd: float
    budget_pct: float | None
    views_28d: int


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


class OverviewOut(BaseModel):
    projects: list[ProjectCardOut]
    quota: QuotaOut
    disk: DiskOut
    alerts: list[AlertOut]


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
    for project in projects:
        context = ProjectContext(project_id=project.id, slug=project.slug)
        summary = await usage_summary(context, session)
        # Teto do projeto inteiro: `provider=""` só casa com orçamentos sem provedor.
        decision = await check_budget(session, project.id, "", Decimal(0), today=today)
        snapshots = await read.latest_snapshots(
            session, project.id, today - timedelta(days=VIEWS_WINDOW_DAYS - 1), today
        )
        by_status = statuses.get(project.id, {})
        # TODO(F4-T14): incluir a receita estimada do mês no cartão do projeto.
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
                spent_month_usd=summary.total_spent_usd,
                budget_pct=summary.project_pct_used,
                views_28d=int(read.summarize(snapshots)["views"]),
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
    )

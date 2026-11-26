"""Matriz de distribuição (F5-T01): o que vai para onde, e o agendamento em várias redes.

A matriz vem da função pura `domain.distribution`. Agendar cria uma publicação por (conta e
formato), exige SEO da própria plataforma e conformidade, e enfileira `publish.upload`. O envio
passa pelo despacho por plataforma de `pipeline.publish`.
"""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.render import Render
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.distribution import AccountRef, PublicationPlan, plan_distribution
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.pipeline.compliance import blocking_error, compliance_report, latest_seo
from autochannel.pipeline.seo_rules import validate_seo
from autochannel.publishers.registry import default_registry

router = APIRouter(
    prefix="/projects/{project_id}/productions/{production_id}", tags=["distribution"]
)


class ScheduleItem(BaseModel):
    social_account_id: uuid.UUID
    format: str
    scheduled_at: datetime | None = None


async def _accounts(session: AsyncSession, project_id: uuid.UUID) -> dict[uuid.UUID, SocialAccount]:
    rows = await session.scalars(
        select(SocialAccount)
        .where(SocialAccount.project_id == project_id)
        .order_by(SocialAccount.connected_at)
    )
    return {account.id: account for account in rows.all()}


async def _plans(
    session: AsyncSession, project_id: uuid.UUID, production_id: uuid.UUID
) -> tuple[list[PublicationPlan], dict[uuid.UUID, SocialAccount]]:
    accounts = await _accounts(session, project_id)
    variants = await session.scalars(
        select(Render.variant).where(
            Render.production_id == production_id,
            Render.project_id == project_id,
            Render.status == "done",
        )
    )
    refs = [
        AccountRef(id=a.id, platform=a.platform, status=a.status, label=a.display_name or a.handle)
        for a in accounts.values()
    ]
    plans = plan_distribution(
        production_id,
        set(variants.all()),
        refs,
        active_platforms=default_registry().platforms(),
    )
    return plans, accounts


@router.get("/distribution")
async def get_distribution(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> list[dict[str, Any]]:
    await get_production_or_404(session, context.project_id, production_id)
    plans, accounts = await _plans(session, context.project_id, production_id)
    rows = await session.scalars(
        select(Publication).where(Publication.production_id == production_id)
    )
    existing = {(row.social_account_id, row.format): row for row in rows.all()}
    items: list[dict[str, Any]] = []
    for plan in plans:
        account = accounts[plan.social_account_id]
        row = existing.get((plan.social_account_id, plan.format))
        items.append(
            {
                "social_account_id": str(plan.social_account_id),
                "account_label": account.display_name or account.handle,
                "platform": plan.platform,
                "format": plan.format,
                "render_variant": plan.render_variant,
                "status": plan.status,
                "reason": plan.reason,
                "publication_id": str(row.id) if row else None,
                "publication_status": row.status if row else None,
            }
        )
    return items


@router.post("/distribution/actions/schedule", status_code=201)
async def schedule_distribution(
    production_id: uuid.UUID,
    body: list[ScheduleItem],
    request: Request,
    session: SessionDep,
    context: ProjectContextDep,
) -> list[dict[str, Any]]:
    production = await get_production_or_404(session, context.project_id, production_id)
    project = await session.get(Project, context.project_id)
    if project is None:
        raise DomainError(code="project.not_found", title="Projeto não encontrado", status=404)
    report = await compliance_report(session, production, project)
    if report.blocking:
        raise blocking_error(report)

    plans, _ = await _plans(session, context.project_id, production_id)
    now = utcnow()
    created: list[dict[str, Any]] = []
    for item in body:
        plan = _find_plan(plans, item)
        if plan.status != "ready":
            raise DomainError(
                code="publication.blocked",
                title="Publicação bloqueada",
                status=409,
                detail=plan.reason,
            )
        publication = await _create_publication(
            session, context.project_id, production, plan, item, now
        )
        await audit_request(
            session,
            request,
            action="publication.schedule",
            entity="publication",
            entity_id=str(publication.id),
            project_id=context.project_id,
            after={"platform": plan.platform, "format": plan.format},
        )
        created.append(
            {
                "id": str(publication.id),
                "platform": plan.platform,
                "format": plan.format,
                "status": publication.status,
                "scheduled_at": publication.scheduled_at.isoformat()
                if publication.scheduled_at
                else None,
            }
        )
    await session.commit()
    return created


def _find_plan(plans: list[PublicationPlan], item: ScheduleItem) -> PublicationPlan:
    for plan in plans:
        if plan.social_account_id == item.social_account_id and plan.format == item.format:
            return plan
    raise DomainError(
        code="distribution.unknown_slot",
        title="Conta e formato fora da matriz",
        status=422,
    )


async def _create_publication(
    session: AsyncSession,
    project_id: uuid.UUID,
    production: Production,
    plan: PublicationPlan,
    item: ScheduleItem,
    now: datetime,
) -> Publication:
    existing = await session.scalar(
        select(Publication).where(
            Publication.production_id == production.id,
            Publication.social_account_id == plan.social_account_id,
            Publication.format == plan.format,
        )
    )
    if existing is not None:
        raise DomainError(
            code="publication.exists",
            title="Essa publicação já existe",
            status=409,
            detail="cada conta e formato aparece uma vez por produção",
        )
    seo = await latest_seo(session, production.id, platform=plan.platform)
    if seo is None:
        raise DomainError(
            code="publication.no_seo",
            title="Falta o SEO da plataforma",
            status=409,
            detail=f"gere o SEO de {plan.platform} antes de agendar",
        )
    # Limites por plataforma: um SEO inválido bloqueia só a publicação dessa rede (F5-T02).
    problems = validate_seo(
        plan.platform,
        title=seo.title,
        description=seo.description,
        tags=list(seo.tags or []),
        hashtags=list(seo.hashtags or []),
    )
    if problems:
        raise DomainError(
            code="publication.seo_invalid",
            title=f"O SEO de {plan.platform} está fora dos limites",
            status=422,
            errors=[{"field": "seo", "message": problem} for problem in problems],
        )
    scheduled_at = item.scheduled_at
    if scheduled_at is not None and scheduled_at.tzinfo is None:
        scheduled_at = scheduled_at.replace(tzinfo=now.tzinfo)
    if scheduled_at is not None and scheduled_at <= now:
        raise DomainError(
            code="publication.schedule_in_past", title="O horário já passou", status=422
        )
    native = default_registry().get(plan.platform).capabilities.native_schedule
    publication = Publication(
        project_id=project_id,
        production_id=production.id,
        social_account_id=plan.social_account_id,
        platform=plan.platform,
        format=plan.format,
        status="queued",
        scheduled_at=scheduled_at,
        use_native_schedule=native,
        created_at=now,
        updated_at=now,
    )
    session.add(publication)
    await session.flush()
    # Sem agendamento nativo, o próprio app espera o horário (ARQUITETURA §5.5).
    run_after = scheduled_at if scheduled_at is not None and not native else None
    await enqueue(
        session,
        "publish.upload",
        {"publication_id": str(publication.id)},
        now=now,
        project_id=project_id,
        run_after=run_after,
        idempotency_key=f"publish-upload:{publication.id}",
    )
    return publication

"""Matriz de distribuição (F5-T01): o que vai para onde, e o agendamento em várias redes.

A matriz vem da função pura `domain.distribution`. Agendar cria uma publicação por (conta e
formato), exige SEO da própria plataforma e conformidade, e enfileira `publish.upload`. O envio
passa pelo despacho por plataforma de `pipeline.publish`.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.pagination import (
    Page,
    PageParams,
    decode_time_id_cursor,
    encode_cursor,
    get_page_params,
)
from autochannel.api.productions.common import get_production_or_404
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.render import Render
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.distribution import (
    PLATFORMS_WITH_RULES,
    AccountRef,
    AccountStatus,
    NetworkPlatform,
    PublicationPlan,
    PublicationStatus,
    plan_distribution,
)
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import JobStatus
from autochannel.pipeline import distribution_state
from autochannel.pipeline.compliance import blocking_error, compliance_report, latest_seo
from autochannel.pipeline.seo_rules import validate_seo
from autochannel.publishers.quota import (
    ACCOUNT_RULES,
    YOUTUBE,
    account_uses,
    next_reset,
    usage_snapshot,
    used_today,
)
from autochannel.publishers.registry import default_registry, upload_rate_key

router = APIRouter(
    prefix="/projects/{project_id}/productions/{production_id}", tags=["distribution"]
)
# Rotas da tela Publicações (F5-T11), por projeto e não por produção.
publications_router = APIRouter(prefix="/projects/{project_id}", tags=["distribution"])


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
        select(Publication).where(
            Publication.project_id == context.project_id,
            Publication.production_id == production_id,
        )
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
    # F5-T19: a produção passa a "publicando" no mesmo commit que enfileira os envios.
    await distribution_state.start_distribution(
        session, project_id=context.project_id, production=production, now=now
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
            Publication.project_id == project_id,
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
    native = default_registry().capabilities(plan.platform).native_schedule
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
    await insert_publication(session, publication)
    # Sem agendamento nativo, o próprio app espera o horário (ARQUITETURA §5.5).
    run_after = scheduled_at if scheduled_at is not None and not native else None
    await enqueue(
        session,
        "publish.upload",
        {"publication_id": str(publication.id)},
        now=now,
        project_id=project_id,
        run_after=run_after,
        rate_key=upload_rate_key(publication.platform, publication.social_account_id),
        idempotency_key=f"publish-upload:{publication.id}",
    )
    return publication


async def insert_publication(session: AsyncSession, publication: Publication) -> None:
    """Grava a publicação; o UNIQUE (produção, conta, formato) vira 409 em vez de 500.

    O pré-check de `_create_publication` cobre o caso comum. Um clique duplo concorrente passa
    por ele e bate no índice, então o savepoint garante a mesma resposta nos dois casos.
    """
    try:
        async with session.begin_nested():
            session.add(publication)
    except IntegrityError as error:
        raise DomainError(
            code="publication.exists",
            title="Essa publicação já existe",
            status=409,
            detail="cada conta e formato aparece uma vez por produção",
        ) from error


# --- Tela Publicações (F5-T11): listagem, contas com cota e ações ---------------------------

UPLOAD_JOB = "publish.upload"
CANCELLED_MESSAGE = "Cancelada pelo usuário."
# Consulta de cota por conta: a publicação de referência é a inexistente (nenhuma fica de fora).
NO_PUBLICATION = uuid.UUID(int=0)
# Ordem da listagem: o instante de exibição (agendamento, ou criação se não há agendamento).
SORT_AT = func.coalesce(Publication.scheduled_at, Publication.created_at)


class PublicationRowOut(BaseModel):
    id: uuid.UUID
    production_id: uuid.UUID
    social_account_id: uuid.UUID
    title: str
    platform: NetworkPlatform
    format: str
    status: PublicationStatus
    scheduled_at: datetime | None
    url: str
    last_error: str
    quota_units_used: int


class QuotaOut(BaseModel):
    used: int
    limit: int
    resets_at: datetime | None


class AccountOut(BaseModel):
    id: uuid.UUID
    platform: NetworkPlatform
    label: str
    status: AccountStatus
    capabilities: dict[str, Any]
    quota: QuotaOut | None


class UnavailableOut(BaseModel):
    platform: NetworkPlatform
    reason: str


class PlatformsOut(BaseModel):
    accounts: list[AccountOut]
    unavailable: list[UnavailableOut]


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _sort_at(publication: Publication) -> datetime:
    return _as_utc(publication.scheduled_at or publication.created_at)


def _row(publication: Publication, title: str) -> PublicationRowOut:
    return PublicationRowOut(
        id=publication.id,
        production_id=publication.production_id,
        social_account_id=publication.social_account_id,
        title=title,
        platform=cast(NetworkPlatform, publication.platform),
        format=publication.format,
        status=cast(PublicationStatus, publication.status),
        scheduled_at=_as_utc(publication.scheduled_at) if publication.scheduled_at else None,
        url=publication.url,
        last_error=publication.last_error,
        quota_units_used=publication.quota_units_used,
    )


async def _publication(
    session: AsyncSession, project_id: uuid.UUID, publication_id: uuid.UUID
) -> Publication:
    publication = await session.get(Publication, publication_id)
    if publication is None or publication.project_id != project_id:
        raise DomainError(
            code="publication.not_found", title="Publicação não encontrada", status=404
        )
    return publication


async def _title(session: AsyncSession, publication: Publication) -> str:
    production = await session.get(Production, publication.production_id)
    return production.working_title if production is not None else ""


async def _quota(session: AsyncSession, account: SocialAccount, now: datetime) -> QuotaOut | None:
    """Uso de cota da conta. Sem regra para a rede (X, por ora), não há cota a mostrar."""
    if account.platform == "youtube":
        # A cota do YouTube é da instalação inteira (ver publishers/quota.py).
        return QuotaOut(
            used=await used_today(session, YOUTUBE, now),
            limit=YOUTUBE.daily_limit,
            resets_at=next_reset(YOUTUBE, now),
        )
    rule = ACCOUNT_RULES.get(account.platform)
    if rule is None:
        return None
    uses = await account_uses(session, account.id, NO_PUBLICATION)
    snapshot = usage_snapshot(rule, uses, now)  # mesma regra de janela da decisão de agendar
    return QuotaOut(used=snapshot.used, limit=snapshot.limit, resets_at=snapshot.resets_at)


@publications_router.get("/publications", response_model=Page[PublicationRowOut])
async def list_publications(
    session: SessionDep,
    context: ProjectContextDep,
    page: Annotated[PageParams, Depends(get_page_params)],
    platform: NetworkPlatform | None = None,
    status: PublicationStatus | None = None,
) -> Page[PublicationRowOut]:
    statement = (
        select(Publication, Production.working_title)
        .join(Production, Production.id == Publication.production_id)
        .where(Publication.project_id == context.project_id)
    )
    if platform is not None:
        statement = statement.where(Publication.platform == platform)
    if status is not None:
        statement = statement.where(Publication.status == status)
    if page.cursor is not None:
        last_at, last_id = decode_time_id_cursor(page.cursor)
        statement = statement.where(
            # A coluna fica à esquerda: com o datetime à esquerda o Python devolve bool, não SQL.
            or_(SORT_AT < last_at, and_(SORT_AT == last_at, Publication.id < last_id))  # noqa: SIM300
        )
    statement = statement.order_by(SORT_AT.desc(), Publication.id.desc()).limit(page.limit + 1)
    rows = (await session.execute(statement)).all()

    has_more = len(rows) > page.limit
    kept = rows[: page.limit]
    next_cursor = None
    if has_more and kept:
        last_publication = kept[-1][0]
        next_cursor = encode_cursor(
            [_sort_at(last_publication).isoformat(), str(last_publication.id)]
        )
    return Page[PublicationRowOut](
        items=[_row(publication, title) for publication, title in kept],
        next_cursor=next_cursor,
    )


@publications_router.get("/platforms", response_model=PlatformsOut)
async def list_platforms(session: SessionDep, context: ProjectContextDep) -> PlatformsOut:
    now = utcnow()
    accounts = (
        await session.scalars(
            select(SocialAccount)
            .where(SocialAccount.project_id == context.project_id)
            .order_by(SocialAccount.connected_at)
        )
    ).all()
    items = [
        AccountOut(
            id=account.id,
            platform=cast(NetworkPlatform, account.platform),
            label=account.display_name or account.handle,
            status=cast(AccountStatus, account.status),
            capabilities=dict(account.capabilities or {}),
            quota=await _quota(session, account, now),
        )
        for account in accounts
    ]
    # Rede com regra na matriz mas sem adaptador ativo (hoje só o X): bloqueada, nunca "pronta".
    active = set(default_registry().platforms())
    unavailable = [
        UnavailableOut(
            platform=cast(NetworkPlatform, platform),
            reason=f"o adaptador de {platform} não está ativo",
        )
        for platform in sorted(PLATFORMS_WITH_RULES)
        if platform not in active
    ]
    return PlatformsOut(accounts=items, unavailable=unavailable)


async def _pending_upload_job(session: AsyncSession, publication: Publication) -> Job | None:
    """Job `publish.upload` da publicação (criado pelo agendamento ou pelo `start_publish`)."""
    jobs = await session.scalars(
        select(Job).where(
            Job.type == UPLOAD_JOB,
            Job.project_id == publication.project_id,
            Job.status.in_([JobStatus.QUEUED.value, JobStatus.LEASED.value]),
        )
    )
    for job in jobs.all():
        if job.payload.get("publication_id") == str(publication.id):
            return job
    return None


@publications_router.post(
    "/publications/{publication_id}/actions/cancel", response_model=PublicationRowOut
)
async def cancel_publication(
    publication_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    context: ProjectContextDep,
) -> PublicationRowOut:
    publication = await _publication(session, context.project_id, publication_id)
    # Só antes do envio: depois dele o vídeo já está na plataforma (e um agendamento remoto
    # não se desfaz aqui).
    if publication.status != "queued":
        raise DomainError(
            code="publication.not_cancellable",
            title="Esta publicação não pode mais ser cancelada",
            status=409,
            detail=f"Status atual: {publication.status}.",
        )
    now = utcnow()
    job = await _pending_upload_job(session, publication)
    if job is not None and job.status == JobStatus.LEASED.value:
        raise DomainError(
            code="publication.in_flight",
            title="O envio já começou",
            status=409,
            detail="aguarde o fim do envio",
        )
    if job is not None:
        job.status = JobStatus.CANCELLED.value
        job.finished_at = now
    # Sem status "cancelada" no modelo: fica como falha com o motivo, e "tentar de novo" a reabre.
    publication.status = "failed"
    publication.last_error = CANCELLED_MESSAGE
    publication.updated_at = now
    await audit_request(
        session,
        request,
        action="publication.cancel",
        entity="publication",
        entity_id=str(publication.id),
        project_id=context.project_id,
        after={"status": "failed"},
    )
    # Cancelar a última publicação aberta pode fechar a produção (as outras já terminaram).
    await distribution_state.close_if_done(
        session,
        project_id=context.project_id,
        production_id=publication.production_id,
        now=now,
    )
    await session.commit()
    request.app.state.event_bus.publish(
        "publication.updated",
        {"publication_id": str(publication.id), "status": publication.status},
        project_id=context.project_id,
    )
    return _row(publication, await _title(session, publication))


@publications_router.post(
    "/publications/{publication_id}/actions/retry", response_model=PublicationRowOut
)
async def retry_publication(
    publication_id: uuid.UUID,
    request: Request,
    session: SessionDep,
    context: ProjectContextDep,
) -> PublicationRowOut:
    publication = await _publication(session, context.project_id, publication_id)
    if publication.status != "failed":
        raise DomainError(
            code="publication.not_retryable",
            title="Só dá para tentar de novo uma publicação com falha",
            status=409,
            detail=f"Status atual: {publication.status}.",
        )
    now = utcnow()
    publication.status = "queued"
    publication.last_error = ""
    publication.updated_at = now
    # Se a produção já tinha fechado como publicada, volta a "publicando" até este envio terminar.
    await distribution_state.reopen_if_closed(
        session, project_id=context.project_id, production_id=publication.production_id, now=now
    )
    # A chave antiga pode já estar concluída; a nova usa o instante, para não reaproveitar o job.
    scheduled = _as_utc(publication.scheduled_at) if publication.scheduled_at else None
    run_after = (
        scheduled if scheduled and not publication.use_native_schedule and scheduled > now else None
    )
    await enqueue(
        session,
        UPLOAD_JOB,
        {"publication_id": str(publication.id)},
        now=now,
        project_id=context.project_id,
        run_after=run_after,
        rate_key=upload_rate_key(publication.platform, publication.social_account_id),
        idempotency_key=f"publish-upload:{publication.id}:retry:{now.isoformat()}",
    )
    await audit_request(
        session,
        request,
        action="publication.retry",
        entity="publication",
        entity_id=str(publication.id),
        project_id=context.project_id,
        after={"status": "queued"},
    )
    await session.commit()
    request.app.state.event_bus.publish(
        "publication.updated",
        {"publication_id": str(publication.id), "status": publication.status},
        project_id=context.project_id,
    )
    return _row(publication, await _title(session, publication))

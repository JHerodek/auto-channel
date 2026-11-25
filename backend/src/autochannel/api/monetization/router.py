"""Monetização, em `/projects/{project_id}/monetization` (F4-T07).

Estágio frente ao YPP (estimativa, com aviso), plano por regra e links de afiliado. Os links ativos
entram na descrição do SEO sempre com o aviso de divulgação. Nenhuma rota chama o YouTube: a coleta
é um job (`monetization.collect`) com cota e rate limiter.
"""

import uuid
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.ideas.schemas import JobAccepted
from autochannel.api.monetization.schemas import (
    LinkIn,
    LinkOut,
    LinkPatch,
    MonetizationOut,
    ProgressOut,
    ThresholdsOut,
    clean_network,
    clean_tags,
)
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.db.models.monetization_link import MonetizationLink
from autochannel.db.models.social_account import UNUSABLE_STATUSES, SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.domain.errors import DomainError
from autochannel.domain.timezones import local_date
from autochannel.jobs.queue import enqueue
from autochannel.pipeline.strategy.monetization import (
    COLLECT,
    ESTIMATE_NOTICE,
    MONETIZATION_KIND,
    plan_for,
    thresholds_from,
    ypp_progress,
)
from autochannel.publishers.youtube.analytics import youtube_analytics_rate_key
from autochannel.settings.service import SettingsService

router = APIRouter(prefix="/projects/{project_id}/monetization", tags=["monetization"])


def _link_out(link: MonetizationLink) -> LinkOut:
    return LinkOut(
        id=link.id,
        name=link.name,
        url=link.url,
        network=link.network,
        tags=list(link.tags or []),
        disclosure_text=link.disclosure_text,
        is_active=link.is_active,
        clicks=link.clicks,
        created_at=link.created_at,
    )


async def _get_link(
    session: AsyncSession, project_id: uuid.UUID, link_id: uuid.UUID
) -> MonetizationLink:
    link = await session.scalar(
        select(MonetizationLink).where(
            MonetizationLink.id == link_id, MonetizationLink.project_id == project_id
        )
    )
    if link is None:
        raise DomainError(
            code="monetization.link_not_found", title="Link não encontrado", status=404
        )
    return link


@router.get("", response_model=MonetizationOut)
async def read_monetization(session: SessionDep, context: ProjectContextDep) -> MonetizationOut:
    resolved = await SettingsService(session).resolve_for("strategy", context.project_id)
    thresholds = thresholds_from(resolved.values)
    links = (
        await session.scalars(
            select(MonetizationLink)
            .where(MonetizationLink.project_id == context.project_id)
            .order_by(MonetizationLink.created_at)
        )
    ).all()
    report = await session.scalar(
        select(StrategyReport)
        .where(
            StrategyReport.project_id == context.project_id,
            StrategyReport.kind == MONETIZATION_KIND,
        )
        .order_by(StrategyReport.period.desc())
        .limit(1)
    )
    thresholds_out = ThresholdsOut(
        subscribers=thresholds.subscribers,
        watch_hours_12m=thresholds.watch_hours_12m,
        shorts_views_90d=thresholds.shorts_views_90d,
        verified_on=thresholds.verified_on,
        verification_status="pendente: conferência na página oficial do YPP",
    )
    link_list = [_link_out(link) for link in links]
    if report is None:
        return MonetizationOut(
            thresholds=thresholds_out,
            estimate_notice=ESTIMATE_NOTICE,
            links=link_list,
            collected_on=None,
            subscribers=None,
            watch_hours_12m=None,
            progress=None,
            plan="Sem dados ainda: rode a coleta do canal para ver o estágio.",
        )

    content: dict[str, Any] = report.content or {}
    subs = content.get("subscribers")
    hours = content.get("watch_hours_12m")
    # Inscritos ocultos (None) não viram zero: sem percentual de inscritos, plano e ETA só
    # com as horas, e `subscribers_hidden` avisa a tela.
    progress = ypp_progress(
        None if subs is None else int(subs),
        float(hours or 0.0),
        int(content.get("shorts_views_90d") or 0),
        thresholds,
        subs_growth_28d=float(content.get("subs_growth_28d") or 0),
        hours_growth_28d=float(content.get("hours_growth_28d") or 0.0),
    )
    progress_out = ProgressOut(
        pct_subscribers=progress.pct_subscribers,
        pct_hours=progress.pct_hours,
        subscribers_hidden=progress.subscribers_hidden,
        pct_shorts=None,
        eligible_long=progress.eligible_long,
        eligible_shorts=None,
        eta_days=progress.eta_days,
    )
    return MonetizationOut(
        thresholds=thresholds_out,
        estimate_notice=ESTIMATE_NOTICE,
        links=link_list,
        collected_on=content.get("collected_on"),
        subscribers=None if subs is None else int(subs),
        watch_hours_12m=None if hours is None else float(hours),
        progress=progress_out,
        plan=plan_for(progress),
    )


@router.post("/actions/collect", status_code=202, response_model=JobAccepted)
async def collect(session: SessionDep, context: ProjectContextDep) -> JSONResponse:
    now = utcnow()
    day = local_date(now, context.timezone).isoformat()  # dia do canal, não o dia UTC
    account_id = await session.scalar(
        select(SocialAccount.id)
        .where(
            SocialAccount.project_id == context.project_id,
            SocialAccount.platform == "youtube",
            SocialAccount.status.not_in(UNUSABLE_STATUSES),
        )
        .limit(1)
    )
    job = await enqueue(
        session,
        COLLECT,
        {"project_id": str(context.project_id)},
        now=now,
        project_id=context.project_id,
        rate_key=youtube_analytics_rate_key(account_id),
        idempotency_key=f"{COLLECT}:{context.project_id}:{day}",
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.get("/links", response_model=list[LinkOut])
async def list_links(session: SessionDep, context: ProjectContextDep) -> list[LinkOut]:
    links = (
        await session.scalars(
            select(MonetizationLink)
            .where(MonetizationLink.project_id == context.project_id)
            .order_by(MonetizationLink.created_at)
        )
    ).all()
    return [_link_out(link) for link in links]


@router.post("/links", status_code=201, response_model=LinkOut)
async def create_link(
    body: LinkIn, session: SessionDep, context: ProjectContextDep, request: Request
) -> LinkOut:
    now = utcnow()
    link = MonetizationLink(
        project_id=context.project_id,
        name=body.name.strip(),
        url=body.url,
        network=clean_network(body.network),
        tags=clean_tags(body.tags),
        disclosure_text=body.disclosure_text,
        is_active=body.is_active,
        clicks=None,
        created_at=now,
        updated_at=now,
    )
    session.add(link)
    await session.flush()
    await audit_request(
        session,
        request,
        action="monetization.link_create",
        entity="monetization_link",
        entity_id=str(link.id),
        project_id=context.project_id,
        after={"name": link.name, "network": link.network},
    )
    await session.commit()
    return _link_out(link)


@router.patch("/links/{link_id}", response_model=LinkOut)
async def update_link(
    link_id: uuid.UUID,
    body: LinkPatch,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> LinkOut:
    link = await _get_link(session, context.project_id, link_id)
    changes = body.model_dump(exclude_unset=True)
    for field, value in changes.items():
        if value is None:  # nenhum campo de link aceita null
            continue
        if field == "network":
            value = clean_network(value)
        elif field == "tags":
            value = clean_tags(value)
        setattr(link, field, value)
    link.updated_at = utcnow()
    await audit_request(
        session,
        request,
        action="monetization.link_update",
        entity="monetization_link",
        entity_id=str(link.id),
        project_id=context.project_id,
        after={"fields": sorted(changes)},
    )
    await session.commit()
    return _link_out(link)


@router.delete("/links/{link_id}", status_code=204)
async def delete_link(
    link_id: uuid.UUID, session: SessionDep, context: ProjectContextDep, request: Request
) -> Response:
    link = await _get_link(session, context.project_id, link_id)
    await audit_request(
        session,
        request,
        action="monetization.link_delete",
        entity="monetization_link",
        entity_id=str(link.id),
        project_id=context.project_id,
        before={"name": link.name, "network": link.network},
    )
    await session.delete(link)
    await session.commit()
    return Response(status_code=204)

"""Estratégia, em `/projects/{project_id}/strategy` (F4-T04: palavras-chave e tendências).

Pesquisar responde 202 com o job; a leitura devolve o último relatório `kind="keywords"`. Criar
ideia grava uma `ideas` com `source="trend"`. Nenhuma rota chama provedor de IA ou YouTube.
"""

import hashlib
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy import and_, select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.ideas.schemas import IdeaOut, JobAccepted
from autochannel.api.strategy.schemas import (
    ApplyHookDirectiveIn,
    CreateKeywordIdeaIn,
    HookDirectiveOut,
    HookExampleOut,
    HooksOut,
    HookTypeOut,
    KeywordItemOut,
    KeywordReportOut,
    KeywordSearchIn,
    PostingSlotOut,
    PostingTimesOut,
)
from autochannel.audit.service import audit_request, client_ip
from autochannel.db.base import utcnow
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.publication import Publication
from autochannel.domain.errors import DomainError
from autochannel.domain.timezones import safe_zone
from autochannel.jobs.queue import enqueue
from autochannel.pipeline.analytics_schedule import as_utc
from autochannel.pipeline.insights import DIRECTIVES_HEADER, TARGET_KIND, apply_insight
from autochannel.pipeline.strategy.hooks import (
    MIN_SAMPLES,
    classify_hook,
    directive_instruction,
    directive_report,
    load_samples,
    top_examples,
    type_stats,
)
from autochannel.pipeline.strategy.keywords import (
    SEARCH_JOB,
    latest_report,
    popularity_source,
    trend_idea,
)
from autochannel.pipeline.strategy.posting_times import (
    PostPerf,
    cell_stats,
    heat_matrix,
    suggest_slots,
)
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.registry import apply_limits, provider_rate_key
from autochannel.settings.service import SettingsService

router = APIRouter(prefix="/projects/{project_id}/strategy", tags=["strategy"])


@router.post("/keywords/actions/search", status_code=202, response_model=JobAccepted)
async def search(
    body: KeywordSearchIn, session: SessionDep, context: ProjectContextDep, request: Request
) -> JSONResponse:
    now = utcnow()
    resolved = await SettingsService(session).resolve_for("ai", context.project_id)
    apply_limits(resolved.values)
    # Clique duplo no mesmo minuto para o mesmo tema gera um único job.
    minute = now.strftime("%Y-%m-%dT%H:%M")
    seed = " ".join(body.seed.split()).lower()
    key = hashlib.sha256(f"{context.project_id}:{seed}:{minute}".encode()).hexdigest()
    job = await enqueue(
        session,
        SEARCH_JOB,
        {"project_id": str(context.project_id), "seed": body.seed},
        now=now,
        project_id=context.project_id,
        rate_key=provider_rate_key(resolved.values),
        idempotency_key=key,
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.get("/keywords", response_model=KeywordReportOut)
async def read_keywords(session: SessionDep, context: ProjectContextDep) -> KeywordReportOut:
    resolved = await SettingsService(session).resolve_for("strategy", context.project_id)
    youtube_suggest = bool(resolved.values.get("youtube_suggest", False))
    report = await latest_report(session, context.project_id)
    if report is None:
        return KeywordReportOut(
            report_id=None,
            seed="",
            created_at=None,
            youtube_suggest=youtube_suggest,
            warnings=[],
            items=[],
        )
    content: dict[str, Any] = report.content or {}
    items = [
        KeywordItemOut(
            term=str(item["term"]),
            score=float(item["score"]),
            sources=[str(source) for source in item.get("sources", [])],
            popularity=None if item.get("popularity") is None else float(item["popularity"]),
            popularity_source=popularity_source(
                [str(source) for source in item.get("sources", [])],
                None if item.get("popularity") is None else float(item["popularity"]),
            ),
            in_titles=bool(item.get("in_titles", False)),
        )
        for item in content.get("items", [])
    ]
    return KeywordReportOut(
        report_id=report.id,
        seed=str(content.get("seed", "")),
        created_at=report.created_at,
        youtube_suggest=youtube_suggest,
        warnings=[str(warning) for warning in content.get("warnings", [])],
        items=items,
    )


@router.post("/keywords/actions/create-idea", status_code=201, response_model=IdeaOut)
async def create_idea(
    body: CreateKeywordIdeaIn, session: SessionDep, context: ProjectContextDep, request: Request
) -> IdeaOut:
    row = trend_idea(context.project_id, body.term.strip())
    session.add(row)
    await session.flush()
    await audit_request(
        session,
        request,
        action="strategy.keyword_idea",
        entity="idea",
        entity_id=str(row.id),
        project_id=context.project_id,
        after={"term": body.term.strip()},
    )
    await session.commit()
    return IdeaOut.model_validate(row)


@router.get("/posting-times", response_model=PostingTimesOut)
async def read_posting_times(
    session: SessionDep,
    context: ProjectContextDep,
    format: Annotated[Literal["long", "short"], Query()] = "long",
) -> PostingTimesOut:
    """Heatmap 7x24 e próximos horários sugeridos, a partir das views em D+7 do projeto.

    `?format=long|short` (padrão `long`): Shorts e vídeos longos têm público e alcance
    diferentes, então cada formato tem o seu heatmap e a sua sugestão, sem misturar."""
    zone = safe_zone(context.timezone)
    tz = zone.key
    rows = (
        await session.execute(
            select(Publication.production_id, Publication.published_at, AnalyticsSnapshot.views)
            .join(
                AnalyticsSnapshot,
                and_(
                    AnalyticsSnapshot.publication_id == Publication.id,
                    AnalyticsSnapshot.window == "d7",
                ),
            )
            .where(
                Publication.project_id == context.project_id,
                Publication.format == format,
                Publication.published_at.is_not(None),
            )
        )
    ).all()
    # Uma amostra por produção: a mesma produção publicada em várias contas não pesa várias
    # vezes. Views = média das publicações; horário = o da primeira publicação.
    by_production: dict[uuid.UUID, list[tuple[datetime, float]]] = {}
    for production_id, published_at, views in rows:
        if published_at is not None:
            by_production.setdefault(production_id, []).append((as_utc(published_at), float(views)))
    posts = [
        PostPerf(
            published_at_utc=min(moment for moment, _ in group),
            views_d7=sum(views for _, views in group) / len(group),
        )
        for group in by_production.values()
    ]
    slots = suggest_slots(posts, tz, utcnow(), count=3)
    stats = cell_stats(posts, tz)
    return PostingTimesOut(
        matrix=heat_matrix(posts, tz),
        mean_views=[[None if cell is None else cell.mean_views for cell in row] for row in stats],
        counts=[[0 if cell is None else cell.count for cell in row] for row in stats],
        suggestions=[
            PostingSlotOut(
                starts_at=slot.starts_at_utc,
                local_time=slot.starts_at_utc.astimezone(zone).strftime("%Y-%m-%dT%H:%M"),
                weekday=slot.weekday,
                hour=slot.hour,
                source=slot.source,
            )
            for slot in slots
        ],
        sample_size=len(posts),
        source=slots[0].source if slots else "niche_default",
    )


@router.get("/hooks", response_model=HooksOut)
async def read_hooks(session: SessionDep, context: ProjectContextDep) -> HooksOut:
    """Ganchos por tipo (com desempenho medido em D+7) e os melhores exemplos reais (F4-T06)."""
    samples = await load_samples(session, context.project_id)
    return HooksOut(
        min_samples=MIN_SAMPLES,
        sample_size=len(samples),
        types=[
            HookTypeOut(
                hook_type=stat.hook_type,
                sample_size=stat.sample_size,
                enough_data=stat.enough_data,
                mean_avg_view_pct=stat.mean_avg_view_pct,
                mean_retention_15s=stat.mean_retention_15s,
            )
            for stat in type_stats(samples)
        ],
        examples=[
            HookExampleOut(
                text=sample.text,
                hook_type=classify_hook(sample.text),
                avg_view_pct=sample.avg_view_pct,
            )
            for sample in top_examples(samples)
        ],
    )


@router.post("/hooks/actions/apply-directive", response_model=HookDirectiveOut)
async def apply_hook_directive(
    body: ApplyHookDirectiveIn, session: SessionDep, context: ProjectContextDep, request: Request
) -> HookDirectiveOut:
    """Botão "Usar como diretriz": nova versão do template de roteiro, via `apply_insight`."""
    now = utcnow()
    samples = await load_samples(session, context.project_id)
    stats = {stat.hook_type: stat for stat in type_stats(samples)}
    chosen = stats[body.hook_type]
    if not chosen.enough_data:
        raise DomainError(
            code="strategy.not_enough_data",
            title="Poucos dados para virar diretriz",
            status=409,
            detail=(
                f"São necessários pelo menos {MIN_SAMPLES} vídeos com esse tipo de gancho; "
                f"há {chosen.sample_size}."
            ),
        )
    active = await get_active_template(session, TARGET_KIND, context.project_id)
    instruction = directive_instruction(body.hook_type)
    if DIRECTIVES_HEADER in active.system_prompt and f"- {instruction}" in (
        active.system_prompt.splitlines()
    ):
        raise DomainError(
            code="strategy.directive_already_applied",
            title="Diretriz já aplicada",
            status=409,
            detail="O roteiro longo já tem essa diretriz. Desfaça-a antes de aplicar de novo.",
        )
    report = directive_report(context.project_id, body.hook_type, chosen.sample_size, now)
    session.add(report)
    template = await apply_insight(
        session,
        project_id=context.project_id,
        report_id=report.id,
        insight_index=0,
        now=now,
        ip=client_ip(request),
    )
    return HookDirectiveOut(template_id=template.id, version=template.version)

"""Estratégia, em `/projects/{project_id}/strategy` (F4-T04: palavras-chave e tendências).

Pesquisar responde 202 com o job; a leitura devolve o último relatório `kind="keywords"`. Criar
ideia grava uma `ideas` com `source="trend"`. Nenhuma rota chama provedor de IA ou YouTube.
"""

import hashlib
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.ideas.schemas import IdeaOut, JobAccepted
from autochannel.api.strategy.schemas import (
    CreateKeywordIdeaIn,
    KeywordItemOut,
    KeywordReportOut,
    KeywordSearchIn,
)
from autochannel.audit.service import audit_request
from autochannel.db.base import utcnow
from autochannel.jobs.queue import enqueue
from autochannel.pipeline.strategy.keywords import SEARCH_JOB, latest_report, trend_idea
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

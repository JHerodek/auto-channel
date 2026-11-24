"""Metadados de publicação: leitura da versão atual e edição (que cria nova versão)."""

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.pipeline.seo_rules import (
    CAPTION_PLATFORMS,
    MAX_TITLE_CHARS,
    tags_cost,
    validate_seo,
)
from autochannel.providers.registry import llm_rate_key

router = APIRouter(prefix="/projects/{project_id}/productions/{production_id}", tags=["seo"])
SUPPORTED_PLATFORMS = ("youtube", *CAPTION_PLATFORMS)


def _platform_query(platform: str = Query("youtube")) -> str:
    """`?platform=`: YouTube por padrão; as outras redes têm a própria versão do SEO (F5-T02)."""
    if platform not in SUPPORTED_PLATFORMS:
        raise DomainError(
            code="seo.platform",
            title="Plataforma sem SEO",
            status=422,
            detail=f"use uma de: {', '.join(SUPPORTED_PLATFORMS)}",
        )
    return platform


PlatformDep = Annotated[str, Depends(_platform_query)]


class SeoIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=60)
    hashtags: list[str] = Field(default_factory=list, max_length=10)
    category: str = Field(default="", max_length=64)


class SeoOut(BaseModel):
    id: str
    version: int
    platform: str
    title: str
    description: str
    tags: list[str]
    hashtags: list[str]
    category: str
    language: str
    made_for_kids: bool
    synthetic_content: bool
    affiliate_block: bool
    created_at: str


def _out(row: SeoMetadata) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "version": row.version,
        "platform": row.platform,
        "title": row.title,
        "description": row.description,
        "tags": row.tags,
        "hashtags": row.hashtags,
        "category": row.category,
        "language": row.language,
        "made_for_kids": row.made_for_kids,
        "synthetic_content": row.synthetic_content,
        "affiliate_block": row.affiliate_block,
        "created_at": row.created_at.isoformat(),
    }


@router.get("/seo", response_model=SeoOut)
async def get_seo(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep, platform: PlatformDep
) -> dict[str, Any]:
    await get_production_or_404(session, context.project_id, production_id)
    row = await session.scalar(
        select(SeoMetadata)
        .where(SeoMetadata.production_id == production_id, SeoMetadata.platform == platform)
        .order_by(SeoMetadata.version.desc())
        .limit(1)
    )
    if row is None:
        raise DomainError(code="seo.not_found", title="Ainda não há metadados", status=404)
    return _out(row)


class SeoCheckOut(BaseModel):
    problems: list[str]
    title_chars: int
    title_max: int
    description_bytes: int
    tags_chars: int
    hashtags: int


@router.post("/seo/validate", response_model=SeoCheckOut)
async def check_seo(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    platform: PlatformDep,
    body: SeoIn,
) -> dict[str, Any]:
    """Regras do YouTube aplicadas ao texto em edição: a UI mostra os contadores e os problemas."""
    await get_production_or_404(session, context.project_id, production_id)
    return {
        "problems": validate_seo(
            platform,
            title=body.title,
            description=body.description,
            tags=body.tags,
            hashtags=body.hashtags,
        ),
        "title_chars": len(body.title),
        "title_max": MAX_TITLE_CHARS,
        "description_bytes": len(body.description.encode("utf-8")),
        "tags_chars": tags_cost(body.tags),
        "hashtags": len(body.hashtags),
    }


@router.put("/seo")
async def edit_seo(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    platform: PlatformDep,
    body: SeoIn,
) -> dict[str, Any]:
    production = await get_production_or_404(session, context.project_id, production_id)
    problems = validate_seo(
        platform,
        title=body.title,
        description=body.description,
        tags=body.tags,
        hashtags=body.hashtags,
    )
    if problems:
        raise DomainError(
            code="seo.invalid",
            title=f"Metadados fora dos limites de {platform}",
            status=422,
            errors=[{"field": "seo", "message": problem} for problem in problems],
        )
    current = await session.scalar(
        select(SeoMetadata)
        .where(SeoMetadata.production_id == production_id, SeoMetadata.platform == platform)
        .order_by(SeoMetadata.version.desc())
        .limit(1)
    )
    now = utcnow()
    # Editar texto não desfaz as respostas de conformidade nem o idioma da versão anterior.
    row = SeoMetadata(
        project_id=context.project_id,
        production_id=production.id,
        platform=platform,
        version=(current.version if current else 0) + 1,
        title=body.title,
        description=body.description,
        tags=body.tags,
        hashtags=body.hashtags,
        category=body.category,
        language=current.language if current else "pt-BR",
        made_for_kids=current.made_for_kids if current else False,
        synthetic_content=current.synthetic_content if current else False,
        affiliate_block=current.affiliate_block if current else False,
        extra=dict(current.extra or {}) if current else {},
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.flush()
    return _out(row)


@router.post("/seo/actions/regenerate", status_code=202)
async def regenerate_seo(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep, platform: PlatformDep
) -> JSONResponse:
    """Enfileira `seo.generate` de novo (nova versão; as anteriores ficam no histórico).

    Sem `idempotency_key` de propósito: a chave devolveria o job anterior já `succeeded` e nada
    seria regenerado. O handler relê roteiro, guardrails e conformidade do banco.
    """
    production = await get_production_or_404(session, context.project_id, production_id)
    if production.status != "REVIEW":
        raise DomainError(
            code="seo.regenerate_invalid_state",
            title="O SEO só pode ser gerado de novo com a produção em revisão",
            status=409,
        )
    job = await enqueue(
        session,
        "seo.generate",
        {"production_id": str(production_id), "platform": platform},
        now=utcnow(),
        project_id=context.project_id,
        rate_key=await llm_rate_key(session, context.project_id),
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})

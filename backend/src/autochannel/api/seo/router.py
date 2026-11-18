"""Metadados de publicação: leitura da versão atual e edição (que cria nova versão)."""

import uuid
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.router import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.domain.errors import DomainError
from autochannel.pipeline.seo_rules import validate_youtube_seo

router = APIRouter(prefix="/projects/{project_id}/productions/{production_id}", tags=["seo"])


class SeoIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=60)
    hashtags: list[str] = Field(default_factory=list, max_length=10)
    category: str = Field(default="", max_length=64)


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


@router.get("/seo")
async def get_seo(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> dict[str, Any]:
    await get_production_or_404(session, context.project_id, production_id)
    row = await session.scalar(
        select(SeoMetadata)
        .where(SeoMetadata.production_id == production_id, SeoMetadata.platform == "youtube")
        .order_by(SeoMetadata.version.desc())
        .limit(1)
    )
    if row is None:
        raise DomainError(code="seo.not_found", title="Ainda não há metadados", status=404)
    return _out(row)


@router.put("/seo")
async def edit_seo(
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    body: SeoIn,
) -> dict[str, Any]:
    production = await get_production_or_404(session, context.project_id, production_id)
    problems = validate_youtube_seo(body.title, body.description, body.tags, body.hashtags)
    if problems:
        raise DomainError(
            code="seo.invalid",
            title="Metadados fora dos limites do YouTube",
            status=422,
            errors=[{"field": "seo", "message": problem} for problem in problems],
        )
    current = await session.scalar(
        select(SeoMetadata.version)
        .where(SeoMetadata.production_id == production_id, SeoMetadata.platform == "youtube")
        .order_by(SeoMetadata.version.desc())
        .limit(1)
    )
    now = utcnow()
    row = SeoMetadata(
        project_id=context.project_id,
        production_id=production.id,
        platform="youtube",
        version=int(current or 0) + 1,
        title=body.title,
        description=body.description,
        tags=body.tags,
        hashtags=body.hashtags,
        category=body.category,
        language="pt-BR",
        made_for_kids=False,
        synthetic_content=False,
        affiliate_block=False,
        created_at=now,
        updated_at=now,
    )
    session.add(row)
    await session.flush()
    return _out(row)

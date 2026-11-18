"""Miniaturas da produção: listagem e seleção (a variante escolhida é só uma por produção)."""

import uuid
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select, update

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.thumbnail import Thumbnail
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.providers.registry import llm_rate_key

router = APIRouter(prefix="/projects/{project_id}/productions/{production_id}", tags=["thumbnails"])


class ThumbnailOut(BaseModel):
    id: str
    variant_index: int
    text: str
    layout: str
    asset_id: str | None
    is_selected: bool


def _out(thumb: Thumbnail) -> dict[str, Any]:
    return {
        "id": str(thumb.id),
        "variant_index": thumb.variant_index,
        "text": thumb.text,
        "layout": thumb.layout,
        "asset_id": str(thumb.asset_id) if thumb.asset_id else None,
        "is_selected": thumb.is_selected,
    }


@router.get("/thumbnails", response_model=list[ThumbnailOut])
async def list_thumbnails(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> list[dict[str, Any]]:
    await get_production_or_404(session, context.project_id, production_id)
    rows = await session.execute(
        select(Thumbnail)
        .where(Thumbnail.production_id == production_id)
        .order_by(Thumbnail.variant_index)
    )
    return [_out(t) for t in rows.scalars().all()]


@router.post("/thumbnails/actions/regenerate", status_code=202)
async def regenerate_thumbnails(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> JSONResponse:
    await get_production_or_404(session, context.project_id, production_id)
    job = await enqueue(
        session,
        "thumbnail.generate",
        {"production_id": str(production_id)},
        now=utcnow(),
        project_id=context.project_id,
        rate_key=await llm_rate_key(session, context.project_id),
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.post("/thumbnails/{thumbnail_id}/actions/select")
async def select_thumbnail(
    production_id: uuid.UUID,
    thumbnail_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    request: Request,
) -> dict[str, Any]:
    await get_production_or_404(session, context.project_id, production_id)
    chosen = await session.get(Thumbnail, thumbnail_id)
    if chosen is None or chosen.production_id != production_id:
        raise DomainError(code="thumbnail.not_found", title="Miniatura não encontrada", status=404)
    now = utcnow()
    await session.execute(
        update(Thumbnail)
        .where(Thumbnail.production_id == production_id)
        .values(is_selected=False, updated_at=now)
    )
    chosen.is_selected = True
    chosen.updated_at = now
    await session.flush()
    return _out(chosen)

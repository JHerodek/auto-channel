"""Mídia da produção para o Estúdio: render final e regeneração da narração (F1-T26a)."""

import uuid
from typing import Any

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.ideas.schemas import JobAccepted
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.render import Render
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue

router = APIRouter(
    prefix="/projects/{project_id}/productions/{production_id}", tags=["productions"]
)
VOICE_REGENERABLE = frozenset({"SCRIPT_REVIEW", "PRODUCING", "STORYBOARD_REVIEW"})


class RenderOut(BaseModel):
    """Render mais recente. `status="none"` quando a produção ainda não tem render."""

    status: str
    version: int | None = None
    duration_s: float | None = None
    output_url: str | None = None


@router.get("/render", response_model=RenderOut)
async def get_latest_render(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> RenderOut:
    await get_production_or_404(session, context.project_id, production_id)
    render = await session.scalar(
        select(Render)
        .where(Render.production_id == production_id)
        .order_by(Render.version.desc())
        .limit(1)
    )
    if render is None:
        return RenderOut(status="none")
    output_url = None
    if render.status == "done" and render.output_asset_id is not None:
        asset = await session.get(Asset, render.output_asset_id)
        if asset is not None:
            output_url = f"/api/v1/projects/{context.project_id}/assets/{asset.id}/content"
    return RenderOut(
        status=render.status,
        version=render.version,
        duration_s=render.duration_s,
        output_url=output_url,
    )


@router.post("/voice/actions/regenerate", status_code=202, response_model=JobAccepted)
async def regenerate_voice(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> JSONResponse:
    production = await get_production_or_404(session, context.project_id, production_id)
    if production.status not in VOICE_REGENERABLE:
        raise DomainError(
            code="voice.not_regenerable",
            title="A narração não pode ser regenerada agora",
            status=409,
            detail=f"A produção está em {production.status}.",
        )
    payload: dict[str, Any] = {"production_id": str(production_id)}
    job = await enqueue(
        session,
        "voice.synthesize",
        payload,
        now=utcnow(),
        project_id=context.project_id,
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})

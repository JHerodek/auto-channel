"""Storyboard da produção e troca de clipe por cena (F1-T14).

Leitura: uma linha por cena, com pôster, narração e clipe (URLs do endpoint de assets).
Ações: busca e escolha de clipe respondem 202 com o job, porque chamam o provedor de stock.
"""

import uuid

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.ideas.schemas import JobAccepted
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.scene import Scene
from autochannel.db.models.voiceover import Voiceover
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.providers.stock.port import STOCK_RATE_KEY

router = APIRouter(prefix="/projects/{project_id}/productions/{production_id}", tags=["storyboard"])


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=120)


class PickIn(BaseModel):
    query: str = Field(min_length=1, max_length=120)
    external_id: str = Field(min_length=1, max_length=200)


class AttributionOut(BaseModel):
    author: str
    provider: str
    license: str
    page_url: str


class StoryboardSceneOut(BaseModel):
    scene_id: str
    position: int
    section: str
    caption_text: str
    poster_url: str | None
    audio_url: str | None
    audio_duration_s: float | None
    clip_url: str | None
    attribution: AttributionOut | None


def _asset_url(project_id: uuid.UUID, asset_id: uuid.UUID) -> str:
    return f"/api/v1/projects/{project_id}/assets/{asset_id}/content"


async def _scene_in_current_script(
    session: SessionDep, project_id: uuid.UUID, production_id: uuid.UUID, scene_id: uuid.UUID
) -> Scene:
    production = await get_production_or_404(session, project_id, production_id)
    scene = await session.get(Scene, scene_id)
    if scene is None or scene.script_id != production.current_script_id:
        raise DomainError(code="scene.not_found", title="Cena não encontrada", status=404)
    return scene


@router.get("/storyboard", response_model=list[StoryboardSceneOut])
async def get_storyboard(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> list[StoryboardSceneOut]:
    production = await get_production_or_404(session, context.project_id, production_id)
    if production.current_script_id is None:
        return []
    scenes = (
        (
            await session.execute(
                select(Scene)
                .where(Scene.script_id == production.current_script_id)
                .order_by(Scene.position)
            )
        )
        .scalars()
        .all()
    )
    voiceover = await session.scalar(
        select(Voiceover).where(
            Voiceover.production_id == production_id,
            Voiceover.script_id == production.current_script_id,
        )
    )
    audio_by_scene = {
        str(entry["scene_id"]): entry for entry in (voiceover.scene_audio if voiceover else [])
    }
    items: list[StoryboardSceneOut] = []
    for scene in scenes:
        audio = audio_by_scene.get(str(scene.id))
        clip = (
            await session.get(Asset, scene.resolved_asset_id) if scene.resolved_asset_id else None
        )
        items.append(
            StoryboardSceneOut(
                scene_id=str(scene.id),
                position=scene.position,
                section=scene.section,
                caption_text=scene.caption_text,
                poster_url=(
                    _asset_url(context.project_id, scene.poster_asset_id)
                    if scene.poster_asset_id
                    else None
                ),
                audio_url=(
                    _asset_url(context.project_id, uuid.UUID(str(audio["asset_id"])))
                    if audio
                    else None
                ),
                audio_duration_s=float(audio["duration_s"]) if audio else None,
                clip_url=(_asset_url(context.project_id, clip.id) if clip is not None else None),
                attribution=(
                    AttributionOut(
                        author=clip.source.get("author", ""),
                        provider=clip.source.get("provider", ""),
                        license=clip.source.get("license", ""),
                        page_url=clip.source.get("url", ""),
                    )
                    if clip is not None and clip.source.get("attribution_required")
                    else None
                ),
            )
        )
    return items


@router.post("/scenes/{scene_id}/actions/search", status_code=202, response_model=JobAccepted)
async def search_scene_clip(
    scene_id: uuid.UUID,
    body: SearchIn,
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
) -> JSONResponse:
    await _scene_in_current_script(session, context.project_id, production_id, scene_id)
    job = await enqueue(
        session,
        "assets.search",
        {
            "production_id": str(production_id),
            "scene_id": str(scene_id),
            "query": body.query,
        },
        now=utcnow(),
        project_id=context.project_id,
        rate_key=STOCK_RATE_KEY,
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.post("/scenes/{scene_id}/actions/pick", status_code=202, response_model=JobAccepted)
async def pick_scene_clip(
    scene_id: uuid.UUID,
    body: PickIn,
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
) -> JSONResponse:
    await _scene_in_current_script(session, context.project_id, production_id, scene_id)
    job = await enqueue(
        session,
        "assets.pick",
        {
            "production_id": str(production_id),
            "scene_id": str(scene_id),
            "query": body.query,
            "external_id": body.external_id,
        },
        now=utcnow(),
        project_id=context.project_id,
        rate_key=STOCK_RATE_KEY,
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})

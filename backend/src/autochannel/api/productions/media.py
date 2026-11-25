"""Mídia da produção para o Estúdio: render final e regeneração da narração (F1-T26a)."""

import uuid
from dataclasses import replace
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.ideas.schemas import JobAccepted
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.brand_kit import BrandKit
from autochannel.db.models.render import Render
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.repositories.render_segments import known_segment_assets
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.render.captions import caption_style_from_brand
from autochannel.render.diff import plan_render, summarize
from autochannel.render.profile import build_profile
from autochannel.render.timeline import Timeline
from autochannel.settings.schemas import RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService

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
    production_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
    variant: Annotated[Literal["long_16x9", "short_9x16"], Query()] = "long_16x9",
) -> RenderOut:
    """Render final mais recente do formato. Prévias de trecho (`range`) não contam: a versão
    numerada delas é outra, e o "render da produção" nunca pode ser um trecho de 10 s."""
    await get_production_or_404(session, context.project_id, production_id)
    render = await session.scalar(
        select(Render)
        .where(Render.production_id == production_id, Render.variant == variant)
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


project_router = APIRouter(prefix="/projects/{project_id}", tags=["publishing"])


class YouTubePublishingOut(BaseModel):
    connected: bool
    audit_approved: bool


class PublishingStatusOut(BaseModel):
    youtube: YouTubePublishingOut


@project_router.get("/publishing-status", response_model=PublishingStatusOut)
async def get_publishing_status(
    session: SessionDep, context: ProjectContextDep
) -> PublishingStatusOut:
    """Conta do YouTube conectada e se a auditoria da API já foi aprovada (sem auditoria, o vídeo
    fica privado; a UI avisa antes de agendar)."""
    account = await session.scalar(
        select(SocialAccount)
        .where(
            SocialAccount.project_id == context.project_id,
            SocialAccount.platform == "youtube",
            SocialAccount.status == "connected",
        )
        .order_by(SocialAccount.connected_at)
        .limit(1)
    )
    return PublishingStatusOut(
        youtube=YouTubePublishingOut(
            connected=account is not None,
            audit_approved=bool(account and account.extra.get("api_audit_approved", False)),
        )
    )


class RenderPlanOut(BaseModel):
    """Quanto do último render seria refeito agora (F3-T02). Zero quando não há render."""

    total: int
    to_render: int
    cached: int


@router.get("/render-plan", response_model=RenderPlanOut)
async def get_render_plan(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> RenderPlanOut:
    await get_production_or_404(session, context.project_id, production_id)
    render = await session.scalar(
        select(Render)
        .where(Render.production_id == production_id, Render.variant == "long_16x9")
        .order_by(Render.version.desc())
        .limit(1)
    )
    if render is None:
        return RenderPlanOut(total=0, to_render=0, cached=0)
    timeline = Timeline.model_validate(render.timeline)
    video = VideoSettings.model_validate(
        (await SettingsService(session).resolve_for("video", context.project_id)).values
    )
    kit = await session.scalar(select(BrandKit).where(BrandKit.project_id == context.project_id))
    style = caption_style_from_brand(kit.colors if kit else None, kit.fonts if kit else None)
    clip_ids = {entry.clip.asset_id for entry in timeline.scenes}
    assets = (
        (
            await session.execute(
                select(Asset).where(Asset.id.in_(clip_ids), Asset.project_id == context.project_id)
            )
        )
        .scalars()
        .all()
    )
    shas = {asset.id: asset.sha256 for asset in assets}
    durations = {asset.id: float(asset.duration_s or 0.0) for asset in assets}
    # mesmo perfil que o job `timeline.build` usa (encoder, preset, crf e gop das Configurações)
    render_values = (await SettingsService(session).resolve_for("render")).values
    profile = await build_profile(RenderSettings.model_validate(render_values), video)
    profile = replace(profile, width=timeline.profile.width, height=timeline.profile.height)
    plans = plan_render(
        timeline,
        profile,
        set(await known_segment_assets(session, context.project_id)),
        clip_sha256_by_asset=shas,
        clip_duration_by_asset=durations,
        caption_style=style,
        vertical_mode=video.vertical_mode if profile.height > profile.width else None,
    )
    return RenderPlanOut(**summarize(plans))

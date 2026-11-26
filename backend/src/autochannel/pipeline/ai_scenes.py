"""Cenas de IA dentro do `assets.resolve` (F3-T09, F3-T22, F3-T27).

O `assets.resolve` só sabe buscar stock. Aqui as cenas que não são de stock ganham o job certo:
imagem por IA, vídeo por IA escolhido na cena e vídeo por IA escolhido pela regra automática
(ComfyUI → Veo → stock). Vídeo pago (Veo) nunca é enfileirado sem a confirmação de custo da cena
(`generate-video`) nem sem o opt-in `auto_paid`.
"""

import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.domain.errors import DomainError
from autochannel.jobs.registry import today_in
from autochannel.pipeline.ai_image import enqueue_image_job
from autochannel.pipeline.script import scene_content_hash
from autochannel.pipeline.video_gen import enqueue_video_job, veo_seconds_used
from autochannel.pipeline.visual_rule import AutoState, choose_visual
from autochannel.providers.video.comfyui import check_connection
from autochannel.settings.schemas import VideoGenSettings
from autochannel.settings.service import SettingsService
from autochannel.usage.budget import check_budget


@dataclass
class AiDispatch:
    taken: set[uuid.UUID] = field(default_factory=set)  # cenas que não são mais de stock
    images: int = 0
    videos: int = 0
    awaiting_confirmation: int = 0  # vídeo pago manual: espera o "Gerar" com custo confirmado


async def _comfy_reachable(cfg: VideoGenSettings) -> bool:
    if "comfyui" not in cfg.preferred:
        return False
    try:
        report = await check_connection(
            cfg.comfyui.url, cfg.comfyui.workflow, allow_remote=cfg.comfyui.allow_remote
        )
    except DomainError:
        return False
    return bool(report["reachable"])


async def _veo_budget_ok(
    session: AsyncSession, project: Project, cfg: VideoGenSettings, clips: int
) -> bool:
    cost = Decimal(str(cfg.veo.clip_seconds * cfg.veo.price_per_second_usd)) * clips
    decision = await check_budget(
        session, project.id, "veo", cost, today=today_in(project.timezone)
    )
    return decision.allowed


def _provider_of(scene: Scene, cfg: VideoGenSettings) -> str:
    return scene.video_gen_provider or next(iter(cfg.preferred), "")


async def dispatch_ai_scenes(
    session: AsyncSession,
    project: Project,
    production: Production,
    scenes: list[Scene],
    only: set[str] | None,
) -> AiDispatch:
    """Enfileira os jobs de IA das cenas sem visual. O chamador grava (commit) a sessão."""
    out = AiDispatch()
    pending = [
        s
        for s in scenes
        if s.resolved_asset_id is None
        and s.asset_override_id is None
        and not s.locked  # cena travada: nada automático (F3-T03)
        and (only is None or str(s.id) in only)
    ]
    raw = (await SettingsService(session).resolve_for("video_gen", project.id)).values
    cfg = VideoGenSettings.model_validate(raw)
    auto_candidates = [
        s for s in pending if s.visual_source == "stock" and s.section in cfg.auto_scenes
    ]
    comfy = await _comfy_reachable(cfg) if cfg.enabled and auto_candidates else False
    seconds_left = (
        cfg.veo.max_seconds_per_production - await veo_seconds_used(session, production.id)
        if cfg.enabled and auto_candidates
        else 0
    )
    veo_planned = 0

    for scene in pending:
        if scene.visual_source == "ai_image":
            await enqueue_image_job(session, project.id, production.id, scene)
            out.taken.add(scene.id)
            out.images += 1
        elif scene.visual_source == "ai_video":
            provider = _provider_of(scene, cfg)
            if provider == "veo":
                out.awaiting_confirmation += 1  # pago: só com a confirmação de custo da cena
            else:
                await enqueue_video_job(
                    session,
                    project_id=project.id,
                    production_id=production.id,
                    scene=scene,
                    provider_name=provider,
                )
                out.videos += 1
            out.taken.add(scene.id)
        elif scene in auto_candidates:
            state = AutoState(
                comfy_reachable=comfy,
                budget_ok=cfg.auto_paid
                and await _veo_budget_ok(session, project, cfg, veo_planned + 1),
                production_seconds_left=seconds_left - veo_planned * cfg.veo.clip_seconds,
            )
            choice = choose_visual(scene.section, cfg, state)
            if choice.source != "ai_video" or choice.provider is None:
                continue  # sobra para o stock
            if choice.provider == "veo":
                veo_planned += 1
            scene.visual_source = "ai_video"
            scene.video_gen_provider = choice.provider
            scene.content_hash = scene_content_hash(scene)
            scene.updated_at = utcnow()
            await session.flush()
            await enqueue_video_job(
                session,
                project_id=project.id,
                production_id=production.id,
                scene=scene,
                provider_name=choice.provider,
                auto=True,
            )
            out.taken.add(scene.id)
            out.videos += 1
    return out


def summary(dispatch: AiDispatch) -> dict[str, Any]:
    return {
        "ai_images": dispatch.images,
        "ai_videos": dispatch.videos,
        "awaiting_confirmation": dispatch.awaiting_confirmation,
    }

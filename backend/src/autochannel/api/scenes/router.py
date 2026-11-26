"""Aba Cenas do Estúdio (F3-T03): termo, legenda, travar, clipe próprio e re-render.

A escolha de clipe do stock (`search`, `pick`) fica em `api/productions/storyboard.py` (F1-T14).
Toda rota confere que a cena pertence ao roteiro atual da produção.
"""

import asyncio
import shutil
import tempfile
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.ideas.schemas import JobAccepted
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import today_in
from autochannel.pipeline.script import scene_content_hash
from autochannel.pipeline.video_gen import MAX_CLIP_SECONDS, enqueue_video_job
from autochannel.settings.schemas import VideoGenSettings
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest, probe_media
from autochannel.storage.local import LocalStorage
from autochannel.usage.budget import check_budget, effective_cap_usd
from autochannel.usage.service import spent_usd

router = APIRouter(
    prefix="/projects/{project_id}/productions/{production_id}/scenes", tags=["scenes"]
)

COST_TOLERANCE = Decimal("0.0001")  # arredondamento do valor mostrado na tela
MAX_UPLOAD_BYTES = 500 * 1024 * 1024
# tipo aceito -> (kind do asset, extensões permitidas)
UPLOAD_TYPES: dict[str, tuple[str, frozenset[str]]] = {
    "video/mp4": ("video", frozenset({".mp4"})),
    "image/jpeg": ("image", frozenset({".jpg", ".jpeg"})),
    "image/png": ("image", frozenset({".png"})),
}


class SceneOut(BaseModel):
    id: uuid.UUID
    position: int
    visual_query_en: str
    caption_text: str
    locked: bool
    asset_override_id: uuid.UUID | None
    content_hash: str
    # origem do visual (F3-T25): stock, ai_image ou ai_video
    visual_source: str = "stock"
    video_prompt: str = ""
    video_gen_provider: str | None = None
    target_duration_s: float = 0.0


class SceneIn(BaseModel):
    visual_query_en: str | None = Field(default=None, min_length=3, max_length=200)
    caption_text: str | None = Field(default=None, max_length=500)
    locked: bool | None = None
    visual_source: Literal["stock", "ai_image", "ai_video"] | None = None
    video_prompt: str | None = Field(default=None, max_length=1000)
    video_gen_provider: Literal["comfyui", "veo"] | None = None


class GenerateVideoIn(BaseModel):
    confirm: bool = False  # sem confirmação explícita nada é enfileirado
    # Provedor pago (Veo): o custo exibido ao usuário. Menor que a estimativa atual (o preço pode
    # ter mudado entre o diálogo e o clique) é recusado.
    confirmed_cost_usd: float | None = Field(default=None, ge=0)


class VideoEstimateOut(BaseModel):
    provider: str | None
    cost_usd: float
    seconds: float
    month_spent_usd: float
    month_cap_usd: float | None
    would_exceed: bool
    needs_confirmation: bool


def _out(scene: Scene) -> SceneOut:
    return SceneOut(
        id=scene.id,
        position=scene.position,
        visual_query_en=scene.visual_query_en,
        caption_text=scene.caption_text,
        locked=scene.locked,
        asset_override_id=scene.asset_override_id,
        content_hash=scene.content_hash,
        visual_source=scene.visual_source,
        video_prompt=scene.video_prompt or "",
        video_gen_provider=scene.video_gen_provider,
        target_duration_s=scene.target_duration_s,
    )


async def _scene_of_current_script(
    session: SessionDep, project_id: uuid.UUID, production_id: uuid.UUID, scene_id: uuid.UUID
) -> Scene:
    production = await get_production_or_404(session, project_id, production_id)
    scene = await session.get(Scene, scene_id)
    if scene is None or scene.script_id != production.current_script_id:
        raise DomainError(code="scene.not_found", title="Cena não encontrada", status=404)
    return scene


def _refresh_hash(scene: Scene, asset_sha: str | None = None) -> None:
    """Recalcula o hash da cena; com clipe próprio, o SHA do arquivo entra no hash."""
    scene.content_hash = scene_content_hash(scene, asset_sha)


@router.get("", response_model=list[SceneOut])
async def list_scenes(
    production_id: uuid.UUID, session: SessionDep, context: ProjectContextDep
) -> list[SceneOut]:
    production = await get_production_or_404(session, context.project_id, production_id)
    if production.current_script_id is None:
        return []
    rows = (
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
    return [_out(scene) for scene in rows]


@router.patch("/{scene_id}", response_model=SceneOut)
async def patch_scene(
    production_id: uuid.UUID,
    scene_id: uuid.UUID,
    body: SceneIn,
    session: SessionDep,
    context: ProjectContextDep,
) -> SceneOut:
    scene = await _scene_of_current_script(session, context.project_id, production_id, scene_id)
    if body.visual_query_en is not None:
        scene.visual_query_en = body.visual_query_en
    if body.caption_text is not None:
        scene.caption_text = body.caption_text
    if body.locked is not None:
        scene.locked = body.locked
    if body.visual_source is not None:
        if body.visual_source != scene.visual_source:
            # o clipe atual era da origem anterior: sem limpar, a cena seguiria com o visual velho
            scene.resolved_asset_id = None
        scene.visual_source = body.visual_source
    if body.video_prompt is not None:
        scene.video_prompt = body.video_prompt
    if body.video_gen_provider is not None:
        scene.video_gen_provider = body.video_gen_provider
    asset_sha = None
    if scene.asset_override_id is not None:
        override = await session.get(Asset, scene.asset_override_id)
        asset_sha = override.sha256 if override is not None else None
    _refresh_hash(scene, asset_sha)
    scene.updated_at = utcnow()
    await session.commit()
    return _out(scene)


@router.post("/{scene_id}/actions/upload", status_code=201, response_model=SceneOut)
async def upload_scene_clip(
    request: Request,
    production_id: uuid.UUID,
    scene_id: uuid.UUID,
    file: Annotated[UploadFile, File()],
    session: SessionDep,
    context: ProjectContextDep,
) -> SceneOut:
    scene = await _scene_of_current_script(session, context.project_id, production_id, scene_id)
    mime = (file.content_type or "").lower()
    extension = Path(file.filename or "").suffix.lower()
    rule = UPLOAD_TYPES.get(mime)
    if rule is None or extension not in rule[1]:
        raise DomainError(
            code="scene.invalid_media",
            title="Tipo de arquivo não aceito",
            status=422,
            errors=[{"field": "file", "message": "use MP4, JPG ou PNG"}],
        )
    kind = rule[0]
    storage_root: Path = request.app.state.storage_root
    storage = LocalStorage(storage_root)
    await asyncio.to_thread(storage_root.mkdir, parents=True, exist_ok=True)
    work = Path(await asyncio.to_thread(tempfile.mkdtemp, prefix="scene-upload-", dir=storage_root))
    src = work / f"upload{extension}"
    try:
        written = 0
        with src.open("wb") as handle:
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    raise DomainError(
                        code="scene.file_too_large",
                        title="Arquivo grande demais",
                        status=413,
                        errors=[{"field": "file", "message": "limite de 500 MB"}],
                    )
                handle.write(chunk)
        duration, width, height = await probe_media(src)
        if kind == "video" and (duration is None or width is None):
            raise DomainError(
                code="scene.invalid_media",
                title="O arquivo não é um vídeo válido",
                status=422,
                errors=[{"field": "file", "message": "o ffprobe não leu o vídeo"}],
            )
        if kind == "image" and (width is None or height is None):
            raise DomainError(
                code="scene.invalid_media",
                title="O arquivo não é uma imagem válida",
                status=422,
                errors=[{"field": "file", "message": "a imagem não pôde ser lida"}],
            )
        asset = await ingest(
            session,
            storage,
            context.project_id,
            src,
            kind,
            source={"provider": "upload", "attribution_required": False},
            retention="until_published",
            delete_source=True,
            duration_s=duration,
            width=width,
            height=height,
        )
    finally:
        shutil.rmtree(work, ignore_errors=True)
    scene.asset_override_id = asset.id
    _refresh_hash(scene, asset.sha256)
    scene.updated_at = utcnow()
    await session.commit()
    return _out(scene)


async def _video_estimate(
    session: SessionDep, project_id: uuid.UUID, scene: Scene
) -> VideoEstimateOut:
    """Custo estimado do vídeo da cena (sem chamar o provedor) e a situação do teto do mês."""
    project = await session.get(Project, project_id)
    timezone = project.timezone if project is not None else "UTC"
    cfg = VideoGenSettings.model_validate(
        (await SettingsService(session).resolve_for("video_gen", project_id)).values
    )
    provider = scene.video_gen_provider or next(iter(cfg.preferred), None)
    duration = min(float(scene.target_duration_s), MAX_CLIP_SECONDS)
    seconds = float(min(round(duration), cfg.veo.clip_seconds)) if provider == "veo" else duration
    cost = round(seconds * cfg.veo.price_per_second_usd, 4) if provider == "veo" else 0.0
    today = today_in(timezone)
    spent = await spent_usd(session, project_id, "veo", today)
    cap = await effective_cap_usd(session, project_id, "veo")
    decision = await check_budget(
        session, project_id, provider or "", Decimal(str(cost)), today=today
    )
    return VideoEstimateOut(
        provider=provider,
        cost_usd=cost,
        seconds=seconds,
        month_spent_usd=float(spent),
        month_cap_usd=float(cap) if cap is not None else None,
        would_exceed=not decision.allowed,
        needs_confirmation=cost > 0,
    )


@router.post("/{scene_id}/actions/estimate-video", response_model=VideoEstimateOut)
async def estimate_scene_video(
    production_id: uuid.UUID,
    scene_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
) -> VideoEstimateOut:
    """Estimativa para o diálogo de confirmação. Não chama o provedor nem gasta nada."""
    scene = await _scene_of_current_script(session, context.project_id, production_id, scene_id)
    return await _video_estimate(session, context.project_id, scene)


@router.post("/{scene_id}/actions/generate-video", status_code=202, response_model=JobAccepted)
async def generate_scene_video(
    production_id: uuid.UUID,
    scene_id: uuid.UUID,
    body: GenerateVideoIn,
    session: SessionDep,
    context: ProjectContextDep,
) -> JSONResponse:
    """Gera o vídeo por IA da cena. Exige `confirm: true`; provedor pago exige também
    `confirmed_cost_usd` igual ou maior que a estimativa atual (409 se menor ou ausente)."""
    scene = await _scene_of_current_script(session, context.project_id, production_id, scene_id)
    if scene.visual_source != "ai_video":
        raise DomainError(
            code="scene.not_ai_video",
            title="A cena não está com origem vídeo por IA",
            status=409,
        )
    estimate = await _video_estimate(session, context.project_id, scene)
    if estimate.needs_confirmation:
        shown = body.confirmed_cost_usd
        if shown is None or Decimal(str(shown)) + COST_TOLERANCE < Decimal(str(estimate.cost_usd)):
            raise DomainError(
                code="video_gen.confirmation_required",
                title="Confirme o custo da geração com IA",
                status=409,
                detail=f"O custo estimado agora é US$ {estimate.cost_usd:.2f}; confirme.",
            )
        if estimate.would_exceed:
            raise DomainError(code="budget.exceeded", title="Teto de gasto estourado", status=409)
    elif not body.confirm:
        raise DomainError(
            code="video_gen.confirmation_required",
            title="Confirme a geração com IA",
            status=422,
            detail="A geração pode ter custo. Confirme o valor estimado antes.",
        )
    job = await enqueue_video_job(
        session,
        project_id=context.project_id,
        production_id=production_id,
        scene=scene,
        provider_name=estimate.provider or "",
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.post("/{scene_id}/actions/rerender", status_code=202, response_model=JobAccepted)
async def rerender_scene(
    production_id: uuid.UUID,
    scene_id: uuid.UUID,
    session: SessionDep,
    context: ProjectContextDep,
) -> JSONResponse:
    await _scene_of_current_script(session, context.project_id, production_id, scene_id)
    job = await enqueue(
        session,
        "timeline.build",
        {"production_id": str(production_id), "variant": "long_16x9"},
        now=utcnow(),
        project_id=context.project_id,
    )
    await session.commit()
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})

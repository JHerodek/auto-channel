"""Job `assets.generate_video` (F3-T22): vídeo por IA de uma cena, retomável e com cache.

Fluxo: cache por `cache_key` (prompt, duração, formato, provedor) → orçamento → `submit` gravando
a operação no `result` do próprio job ANTES de aguardar → `poll` com intervalo crescente e teto
de tempo → `download` → mezanino → `ingest` (conteúdo sintético) → `record_usage`.
Se o job for reexecutado (reinício), retoma o `poll` da operação gravada em vez de pagar de novo.
"""

import asyncio
import hashlib
import shutil
import tempfile
import time
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.video.port import VideoGenHandle, VideoGenRequest
from autochannel.providers.video.veo import check_production_limit
from autochannel.render.ffmpeg.mezzanine import build_mezzanine
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage
from autochannel.usage.service import record_usage

# intervalo entre `poll` (segundos): 5 → 15 → 30 e fica em 30
POLL_DELAYS: tuple[float, ...] = (5.0, 15.0, 30.0)
DEFAULT_WIDTH = 1280
DEFAULT_HEIGHT = 720
MAX_CLIP_SECONDS = 10.0


async def _veo_seconds_used(session: Any, production_id: uuid.UUID) -> int:
    """Segundos de Veo já gerados na produção (clipes efetivos registrados no asset)."""
    rows = (
        await session.execute(
            select(Asset.duration_s)
            .join(Scene, Scene.resolved_asset_id == Asset.id)
            .join(Script, Script.id == Scene.script_id)
            .where(
                Script.production_id == production_id, Asset.source["provider"].as_string() == "veo"
            )
        )
    ).scalars()
    return round(sum(float(value or 0) for value in rows))


def cache_key_of(prompt: str, duration_s: float, width: int, height: int, provider: str) -> str:
    raw = f"{prompt}|{duration_s:.2f}|{width}x{height}|{provider}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def _stored_operation(session: Any, job_id: uuid.UUID) -> str | None:
    job = await session.get(Job, job_id)
    if job is None or not job.result:
        return None
    operation = job.result.get("operation_id")
    return str(operation) if operation else None


async def _store_operation(session: Any, job_id: uuid.UUID, handle: VideoGenHandle) -> None:
    job = await session.get(Job, job_id)
    if job is not None:
        job.result = {"operation_id": handle.operation_id, "provider": handle.provider}
        await session.commit()


@job_handler("assets.generate_video")
async def generate_scene_video(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    scene_id = uuid.UUID(str(payload["scene_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        scene = await session.get(Scene, scene_id)
        if production is None or scene is None:
            raise PermanentError("scene.not_found", "cena ou produção não existe")
        if scene.visual_source != "ai_video":
            raise PermanentError("scene.not_ai_video", "a cena não é de vídeo por IA")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).video_gen(project.id, scene.video_gen_provider)
        if provider is None:
            raise PermanentError("video_gen.unavailable", "nenhum provedor de vídeo disponível")
        prompt = scene.video_prompt or scene.visual_query_en
        duration = min(float(scene.target_duration_s), MAX_CLIP_SECONDS)
        project_id, scene_position = project.id, scene.position

    req = VideoGenRequest(
        prompt=prompt, duration_s=duration, width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT
    )
    key = cache_key_of(prompt, duration, req.width, req.height, provider.name)

    # 1) cache: mesmo pedido já gerado vira asset de novo, sem custo
    async with ctx.session_factory() as session:
        cached = await session.scalar(
            select(Asset).where(
                Asset.project_id == project_id, Asset.source["cache_key"].as_string() == key
            )
        )
        if cached is not None:
            scene = await session.get(Scene, scene_id)
            if scene is not None:
                scene.resolved_asset_id = cached.id
            await session.commit()
            return {"reused": True, "asset_id": str(cached.id)}

    # 2) limite de segundos do Veo por produção, depois o orçamento, antes de qualquer chamada paga
    cost = float(provider.estimate_cost_usd(req))
    if provider.name == "veo":
        async with ctx.session_factory() as session:
            used = await _veo_seconds_used(session, production_id)
        check_production_limit(used, round(min(duration, provider.cfg.clip_seconds)), provider.cfg)
    try:
        await ctx.require_budget(provider.name, Decimal(str(cost)))
    except PermanentError as error:
        if error.code != "budget.exceeded":
            raise
        # F3-T27: sem orçamento, a cena volta para stock em vez de falhar a produção
        await _fall_back_to_stock(ctx, production_id, scene_id)
        return {"fallback": "stock", "reason": "budget.exceeded"}

    # 3) submete (ou retoma a operação já gravada no job)
    async with ctx.session_factory() as session:
        operation = await _stored_operation(session, ctx.job_id)
    if operation is not None:
        handle = VideoGenHandle(provider=provider.name, operation_id=operation)
    else:
        handle = await provider.submit(req)
        async with ctx.session_factory() as session:
            await _store_operation(session, ctx.job_id, handle)

    # 4) aguarda com intervalo crescente e teto de tempo
    async with ctx.session_factory() as session:
        settings_values = (
            await SettingsService(session).resolve_for("video_gen", project_id)
        ).values
    timeout_s = int(settings_values["timeout_min"]) * 60  # video_gen.timeout_min (padrão 15)
    started = time.monotonic()
    attempt = 0
    while True:
        status = await provider.poll(handle)
        if status.state == "succeeded":
            break
        if status.state in ("failed", "cancelled"):
            raise PermanentError("video_gen.failed", status.error or "o provedor falhou")
        if time.monotonic() - started > timeout_s:
            await provider.cancel(handle)
            raise RetryableError("video_gen.timeout", "o vídeo demorou demais; tente de novo")
        await asyncio.sleep(POLL_DELAYS[min(attempt, len(POLL_DELAYS) - 1)])
        attempt += 1

    # 5) baixa, normaliza para o formato da cena e registra como conteúdo sintético
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="videogen-", dir=ctx.storage_root))
    try:
        raw = await provider.download(handle, work / "raw.mp4")
        mezz = work / "mezz.mp4"
        await build_mezzanine(raw, mezz, scene_seconds=duration, width=req.width, height=req.height)
        async with ctx.session_factory() as session:
            asset = await ingest(
                session,
                storage,
                project_id,
                mezz,
                "video",
                source={
                    "provider": provider.name,
                    "model": getattr(provider, "model", provider.name),
                    "prompt": prompt[:500],
                    "cache_key": key,
                    "synthetic": True,
                    "cost_usd": cost,
                },
                retention="until_published",
                delete_source=True,
            )
            scene = await session.get(Scene, scene_id)
            if scene is not None:
                scene.resolved_asset_id = asset.id
                scene.updated_at = utcnow()
            project = await session.get(Project, project_id)
            timezone = project.timezone if project is not None else "UTC"
            await record_usage(
                session,
                project_id=project_id,
                provider=provider.name,
                metric="api_calls",
                quantity=Decimal(1),
                cost_usd=Decimal(str(cost)),
                job_id=ctx.job_id,
                occurred_on=today_in(timezone),
            )
            await enqueue(
                session,
                "storyboard.build",
                {"production_id": str(production_id)},
                now=utcnow(),
                project_id=project_id,
            )
            await session.commit()
    finally:
        await asyncio.to_thread(shutil.rmtree, work, True)
    return {"asset_id": str(asset.id), "scene_position": scene_position, "cost_usd": cost}


async def _fall_back_to_stock(
    ctx: JobContext, production_id: uuid.UUID, scene_id: uuid.UUID
) -> None:
    """Troca a origem da cena para stock e enfileira a resolução de stock dela (F3-T27)."""
    async with ctx.session_factory() as session:
        scene = await session.get(Scene, scene_id)
        if scene is None or scene.project_id != ctx.project_id:
            return
        scene.visual_source = "stock"
        scene.updated_at = utcnow()
        await enqueue(
            session,
            "assets.resolve",
            {"production_id": str(production_id), "scene_ids": [str(scene_id)]},
            now=utcnow(),
            project_id=ctx.project_id,
            rate_key="pexels:default",
        )
        await session.commit()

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
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.usage_record import UsageRecord
from autochannel.jobs.errors import PermanentError, RetryableError, sanitize_error_message
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.jobs.types import Capability, JobStatus
from autochannel.pipeline.script import scene_content_hash
from autochannel.providers.registry import ProviderRegistry, video_rate_key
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
SECONDS_METRIC = "video_seconds"
FALLBACK_CODES = frozenset({"budget.exceeded", "budget.no_cap"})


async def veo_seconds_used(session: AsyncSession, production_id: uuid.UUID) -> int:
    """Segundos de Veo já pedidos na produção, somados de `usage_records` (fonte única do gasto).

    O registro nasce logo após o `submit`, então um clipe em andamento já conta (o limite não é
    furado por jobs concorrentes nem por clipes que ainda não viraram asset).
    """
    rows = (
        await session.execute(
            select(UsageRecord.quantity)
            .join(Job, Job.id == UsageRecord.job_id)
            .where(
                UsageRecord.provider == "veo",
                UsageRecord.metric == SECONDS_METRIC,
                Job.payload["production_id"].as_string() == str(production_id),
            )
        )
    ).scalars()
    return round(sum(float(value or 0) for value in rows))


def cache_key_of(
    prompt: str, duration_s: float, width: int, height: int, provider: str, model: str = ""
) -> str:
    """Chave do cache: tudo que muda o resultado (inclui modelo ou workflow)."""
    raw = f"{prompt}|{duration_s:.2f}|{width}x{height}|{provider}|{model}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def model_of(provider: Any) -> str:
    """Modelo (Veo) ou workflow (ComfyUI) que o provedor usa."""
    cfg = getattr(provider, "cfg", None)
    return str(
        getattr(cfg, "model", None)
        or getattr(provider, "workflow_name", None)
        or getattr(provider, "model", None)
        or provider.name
    )


async def enqueue_video_job(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    production_id: uuid.UUID,
    scene: Scene,
    provider_name: str,
    auto: bool = False,
) -> Job:
    """Enfileira `assets.generate_video` com o limite do provedor (`veo:<credencial>` ou
    `comfyui:local`, uma geração por vez). A chave inclui o hash da cena, que já embute prompt,
    origem e provedor: mudar qualquer um permite gerar de novo."""
    return await enqueue(
        session,
        "assets.generate_video",
        {"production_id": str(production_id), "scene_id": str(scene.id), "auto": auto},
        now=utcnow(),
        project_id=project_id,
        required_capability=Capability.GPU if provider_name == "comfyui" else Capability.IO,
        rate_key=await video_rate_key(session, project_id, provider_name),
        idempotency_key=f"assets.generate_video:{scene.id}:{scene.content_hash}",
    )


async def _stored_operation(session: Any, job_id: uuid.UUID) -> str | None:
    job = await session.get(Job, job_id)
    if job is None or not job.result:
        return None
    operation = job.result.get("operation_id")
    return str(operation) if operation else None


async def _job_cancelled(ctx: JobContext) -> bool:
    async with ctx.session_factory() as session:
        job = await session.get(Job, ctx.job_id)
        return job is not None and job.status == JobStatus.CANCELLED.value


async def _record_submit(
    ctx: JobContext,
    handle: VideoGenHandle,
    *,
    project_id: uuid.UUID,
    provider: str,
    seconds: float,
    cost: float,
) -> None:
    """Grava a operação no job e o uso (chamada e segundos) na mesma transação, logo após o
    `submit`: o gasto vale desde o pedido, mesmo que o app caia ou o vídeo falhe depois."""
    async with ctx.session_factory() as session:
        job = await session.get(Job, ctx.job_id)
        if job is not None:
            job.result = {"operation_id": handle.operation_id, "provider": handle.provider}
        project = await session.get(Project, project_id)
        today = today_in(project.timezone if project is not None else "UTC")
        await record_usage(
            session,
            project_id=project_id,
            provider=provider,
            metric="api_calls",
            quantity=Decimal(1),
            cost_usd=Decimal(str(cost)),
            job_id=ctx.job_id,
            occurred_on=today,
        )
        await record_usage(
            session,
            project_id=project_id,
            provider=provider,
            metric=SECONDS_METRIC,
            quantity=Decimal(str(seconds)),
            cost_usd=Decimal(0),
            job_id=ctx.job_id,
            occurred_on=today,
        )
        await session.commit()


async def _forget_operation(ctx: JobContext) -> None:
    async with ctx.session_factory() as session:
        job = await session.get(Job, ctx.job_id)
        if job is not None:
            job.result = None
            await session.commit()


@job_handler("assets.generate_video")
async def generate_scene_video(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Gera o vídeo da cena. Cena escolhida pela regra automática (`auto`) que falha de forma
    permanente volta para stock em vez de parar a produção (F3-T27)."""
    production_id = uuid.UUID(str(payload["production_id"]))
    scene_id = uuid.UUID(str(payload["scene_id"]))
    try:
        return await _generate(ctx, production_id, scene_id)
    except PermanentError as error:
        if error.code not in FALLBACK_CODES and not payload.get("auto"):
            raise
        # sem orçamento ou falha numa escolha automática: a cena volta para stock
        await _fall_back_to_stock(ctx, production_id, scene_id)
        return {"fallback": "stock", "reason": error.code}


async def _generate(
    ctx: JobContext, production_id: uuid.UUID, scene_id: uuid.UUID
) -> dict[str, Any]:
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
        settings_values = (
            await SettingsService(session).resolve_for("video_gen", project_id)
        ).values

    req = VideoGenRequest(
        prompt=prompt, duration_s=duration, width=DEFAULT_WIDTH, height=DEFAULT_HEIGHT
    )
    model = model_of(provider)
    key = cache_key_of(prompt, duration, req.width, req.height, provider.name, model)

    # 1) cache: mesmo pedido já gerado vira asset de novo, sem custo
    async with ctx.session_factory() as session:
        cached = await session.scalar(
            select(Asset).where(
                Asset.project_id == project_id, Asset.source["cache_key"].as_string() == key
            )
        )
        if cached is not None:
            scene = await session.get(Scene, scene_id)
            if scene is not None and scene.resolved_asset_id is None:
                scene.resolved_asset_id = cached.id
            await session.commit()
            return {"reused": True, "asset_id": str(cached.id)}

    # 2) retomada: operação já paga e gravada no job. Não passa de novo pelo orçamento nem pelo
    # limite de segundos: o gasto já está registrado e seria contado duas vezes.
    async with ctx.session_factory() as session:
        operation = await _stored_operation(session, ctx.job_id)
    cost = float(provider.estimate_cost_usd(req))
    if operation is not None:
        handle = VideoGenHandle(provider=provider.name, operation_id=operation)
    else:
        # limite de segundos por produção (de `usage_records`) e orçamento, antes de pagar
        seconds = duration
        if provider.name == "veo":
            seconds = round(min(duration, provider.cfg.clip_seconds))
            async with ctx.session_factory() as session:
                used = await veo_seconds_used(session, production_id)
            check_production_limit(used, int(seconds), provider.cfg)
        await ctx.require_budget(provider.name, Decimal(str(cost)))
        handle = await provider.submit(req)
        await _record_submit(
            ctx, handle, project_id=project_id, provider=provider.name, seconds=seconds, cost=cost
        )

    # 3) aguarda com intervalo crescente, teto de tempo e cancelamento
    timeout_s = int(settings_values["timeout_min"]) * 60  # video_gen.timeout_min (padrão 15)
    started = time.monotonic()
    attempt = 0
    while True:
        status = await provider.poll(handle)
        if status.state == "succeeded":
            break
        if status.state in ("failed", "cancelled"):
            raise PermanentError(
                "video_gen.failed", sanitize_error_message(status.error or "o provedor falhou")
            )
        if await _job_cancelled(ctx):
            await provider.cancel(handle)
            raise PermanentError("video_gen.cancelled", "geração cancelada")
        if time.monotonic() - started > timeout_s:
            await provider.cancel(handle)
            await _forget_operation(ctx)  # cancelada: um retry não deve retomar a operação morta
            if provider.name == "veo":
                # pago: repetir sozinho cobraria de novo; o usuário decide
                raise PermanentError("video_gen.timeout", "o vídeo demorou demais; tente de novo")
            raise RetryableError("video_gen.timeout", "o vídeo demorou demais; tente de novo")
        await asyncio.sleep(POLL_DELAYS[min(attempt, len(POLL_DELAYS) - 1)])
        attempt += 1

    # 4) baixa, normaliza para o formato da cena e registra como conteúdo sintético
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
                    "model": model,
                    "prompt": prompt[:500],
                    "cache_key": key,
                    "synthetic": True,
                    "cost_usd": cost,
                },
                retention="until_published",
                delete_source=True,
            )
            scene = await session.get(Scene, scene_id)
            if scene is not None and scene.resolved_asset_id is None:
                scene.resolved_asset_id = asset.id
                scene.updated_at = utcnow()
            await enqueue(
                session,
                "storyboard.build",
                {"production_id": str(production_id)},
                now=utcnow(),
                project_id=project_id,
                idempotency_key=f"storyboard.build:{production_id}:{asset.id}",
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
        scene.video_gen_provider = None
        scene.content_hash = scene_content_hash(scene)
        scene.updated_at = utcnow()
        job = await session.get(Job, ctx.job_id)
        if job is not None:
            job.progress_message = "Vídeo por IA indisponível; usando stock"
        await enqueue(
            session,
            "assets.resolve",
            {"production_id": str(production_id), "scene_ids": [str(scene_id)]},
            now=utcnow(),
            project_id=ctx.project_id,
            rate_key="stock:default",
        )
        await session.commit()

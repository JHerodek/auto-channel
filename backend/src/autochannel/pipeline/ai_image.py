"""Job `assets.generate_image` (F3-T09): gera a imagem de uma cena `ai_image` e a registra.

Antes da chamada paga, o orçamento é checado (F0-T20). A imagem entra como asset `image` com
marca de conteúdo sintético; o uso fica em `usage_records` com o custo por imagem.
"""

import asyncio
import hashlib
import shutil
import tempfile
import uuid
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.providers.registry import ProviderRegistry
from autochannel.render.profile import build_profile
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.schemas import RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage
from autochannel.usage.service import record_usage

AI_IMAGE_RATE_KEY = "gemini-image:default"


async def enqueue_image_job(
    session: AsyncSession, project_id: uuid.UUID, production_id: uuid.UUID, scene: Scene
) -> Job:
    """Enfileira `assets.generate_image` da cena, com o limite `gemini-image`. A chave junta a cena
    e o hash do que define a imagem (hash da cena e prompt), então pedir de novo sem mudar nada
    não gera (nem cobra) outra imagem."""
    digest = hashlib.sha256(
        f"{scene.content_hash}|{scene.visual_prompt or scene.visual_query_en}".encode()
    ).hexdigest()[:16]
    return await enqueue(
        session,
        "assets.generate_image",
        {"production_id": str(production_id), "scene_id": str(scene.id)},
        now=utcnow(),
        project_id=project_id,
        rate_key=AI_IMAGE_RATE_KEY,
        idempotency_key=f"assets.generate_image:{scene.id}:{digest}",
    )


async def _production_scene(
    session: AsyncSession, project_id: uuid.UUID, production_id: uuid.UUID, scene_id: uuid.UUID
) -> Scene | None:
    """A cena só vale se for do mesmo projeto e de um roteiro desta produção."""
    return await session.scalar(
        select(Scene)
        .join(Script, Script.id == Scene.script_id)
        .where(
            Scene.id == scene_id,
            Scene.project_id == project_id,
            Script.production_id == production_id,
        )
    )


@job_handler("assets.generate_image")
async def generate_scene_image(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    scene_id = uuid.UUID(str(payload["scene_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    async with ctx.session_factory() as session:
        production_query = select(Production).where(Production.id == production_id)
        if ctx.project_id is not None:
            production_query = production_query.where(Production.project_id == ctx.project_id)
        production = await session.scalar(production_query)
        project = await session.get(Project, production.project_id) if production else None
        scene = (
            await _production_scene(session, production.project_id, production.id, scene_id)
            if production
            else None
        )
        if production is None or project is None or scene is None:
            raise PermanentError("scene.not_found", "cena ou produção não existe")
        if scene.resolved_asset_id is not None:
            return {"already": True}
        prompt = scene.visual_prompt or scene.visual_query_en
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).image(
            project.id,
            before_call=lambda cost: ctx.require_budget("gemini", cost),
        )
        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        profile = await build_profile(
            RenderSettings.model_validate(render_values),
            VideoSettings.model_validate(video_values),
        )
        project_id, timezone = project.id, project.timezone
        price = Decimal(str(getattr(provider, "price_usd", 0)))  # fake não cobra

    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work = Path(await asyncio.to_thread(tempfile.mkdtemp, prefix="ai-image-", dir=ctx.storage_root))
    try:
        result = await provider.generate(
            prompt, width=profile.width, height=profile.height, out_dir=work
        )
        async with ctx.session_factory() as session:
            asset = await ingest(
                session,
                storage,
                project_id,
                result.path,
                "image",
                source={
                    "provider": result.provider,
                    "model": result.model,
                    "synthetic": True,
                    "license": "gerado por IA",
                },
                retention="until_published",
                delete_source=True,
                width=result.width,
                height=result.height,
            )
            scene = await _production_scene(session, project_id, production_id, scene_id)
            # outra geração pode ter preenchido a cena enquanto esta rodava: não sobrescreve
            if scene is not None and scene.resolved_asset_id is None:
                scene.resolved_asset_id = asset.id
                scene.updated_at = utcnow()
            if result.provider == "gemini":
                await record_usage(
                    session,
                    project_id=project_id,
                    provider="gemini",
                    metric="images",
                    quantity=Decimal(1),
                    cost_usd=price,
                    job_id=ctx.job_id,
                    occurred_on=today_in(timezone),
                )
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
    return {"asset_id": str(asset.id), "provider": result.provider}

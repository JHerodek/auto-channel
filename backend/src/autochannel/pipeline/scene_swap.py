"""Troca de clipe de uma cena: `assets.search` (candidatos) e `assets.pick` (baixa o escolhido).

Os dois rodam em job, porque chamam o provedor de stock (nada de API externa fora de job).
A busca devolve os candidatos no resultado do job. A escolha troca `resolved_asset_id` da cena,
recalcula o `content_hash` e zera o pôster, que o `storyboard.build` refaz.
"""

import asyncio
import hashlib
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.providers.registry import ProviderRegistry
from autochannel.providers.stock.port import StockCandidate, StockMediaProvider
from autochannel.render.ffmpeg.mezzanine import build_mezzanine
from autochannel.render.profile import build_profile
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.schemas import RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage


@dataclass(frozen=True)
class _SwapContext:
    project_id: uuid.UUID
    target_s: float
    provider: StockMediaProvider
    width: int
    height: int


def _candidate_json(candidate: StockCandidate) -> dict[str, Any]:
    return {
        "external_id": candidate.external_id,
        "preview_url": candidate.preview_url,
        "duration_s": candidate.duration_s,
        "width": candidate.width,
        "height": candidate.height,
        "author": candidate.author,
        "page_url": candidate.page_url,
        "license": candidate.license,
        "attribution_required": candidate.attribution_required,
    }


async def _load_context(
    ctx: JobContext, production_id: uuid.UUID, scene_id: uuid.UUID
) -> _SwapContext:
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        scene = await session.get(Scene, scene_id)
        if scene is None or scene.script_id != production.current_script_id:
            raise PermanentError("scene.not_found", "a cena não pertence ao roteiro atual")
        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        profile = await build_profile(
            RenderSettings.model_validate(render_values),
            VideoSettings.model_validate(video_values),
        )
        kek = ctx.kek or kek_from_env("")
        provider = await ProviderRegistry(
            CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
        ).stock(project.id, ctx.session_factory)
        return _SwapContext(
            project_id=project.id,
            target_s=scene.target_duration_s,
            provider=provider,
            width=profile.width,
            height=profile.height,
        )


@job_handler("assets.search")
async def search_clips(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    scene_id = uuid.UUID(str(payload["scene_id"]))
    query = str(payload["query"]).strip()
    if not query:
        raise PermanentError("search.empty_query", "informe o termo da busca")
    swap = await _load_context(ctx, production_id, scene_id)
    candidates = await swap.provider.search(query, min_width=swap.width, orientation="landscape")
    return {"query": query, "candidates": [_candidate_json(c) for c in candidates]}


@job_handler("assets.pick")
async def pick_clip(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    scene_id = uuid.UUID(str(payload["scene_id"]))
    query = str(payload["query"]).strip()
    external_id = str(payload["external_id"])
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)

    swap = await _load_context(ctx, production_id, scene_id)
    candidates = await swap.provider.search(query, min_width=swap.width, orientation="landscape")
    chosen = next((c for c in candidates if c.external_id == external_id), None)
    if chosen is None:
        raise PermanentError("pick.not_found", "o clipe escolhido não está mais nos resultados")

    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="pick-", dir=ctx.storage_root))
    try:
        raw = work_dir / f"raw-{uuid.uuid4().hex}.mp4"
        mezz = work_dir / f"mezz-{uuid.uuid4().hex}.mp4"
        await swap.provider.download(chosen, raw)
        await build_mezzanine(
            raw, mezz, scene_seconds=swap.target_s, width=swap.width, height=swap.height
        )
        await asyncio.to_thread(raw.unlink, True)
        async with ctx.session_factory() as session:
            asset = await ingest(
                session,
                storage,
                swap.project_id,
                mezz,
                "video",
                source={
                    "provider": swap.provider.name,
                    "external_id": chosen.external_id,
                    "url": chosen.page_url,
                    "author": chosen.author,
                    "license": chosen.license,
                    "attribution_required": chosen.attribution_required,
                    "loop": False,
                },
                retention="until_published",
                delete_source=True,
            )
            row = await session.get(Scene, scene_id)
            if row is None:
                raise PermanentError("scene.not_found", "a cena sumiu durante a troca")
            row.resolved_asset_id = asset.id
            row.poster_asset_id = None  # o pôster é refeito pelo storyboard.build
            row.content_hash = hashlib.sha256(asset.sha256.encode()).hexdigest()
            row.updated_at = utcnow()
            await enqueue(
                session,
                "storyboard.build",
                {"production_id": str(production_id)},
                now=utcnow(),
                project_id=swap.project_id,
            )
            await session.commit()
    finally:
        await asyncio.to_thread(shutil.rmtree, work_dir, True)
    return {"asset_id": str(asset.id), "external_id": chosen.external_id}

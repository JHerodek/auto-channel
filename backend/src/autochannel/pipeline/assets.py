"""Job `assets.resolve`: escolhe um clipe de stock para cada cena, baixa, recorta e registra.

Idempotente: cena que já tem `resolved_asset_id` não baixa nada de novo. Um clipe não se repete
dentro da mesma produção. Cena sem mídia não derruba as outras: o job termina como permanente
listando só as cenas que falharam.
"""

import asyncio
import shutil
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline.ai_scenes import dispatch_ai_scenes
from autochannel.pipeline.ai_scenes import summary as ai_summary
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
from autochannel.storage.usage import ensure_space


@dataclass
class _Plan:
    scene_id: uuid.UUID
    position: int
    query: str
    target_s: float


def _short_query(query: str) -> str:
    return " ".join(query.split()[:2])


async def _used_external_ids(session: AsyncSession, script_id: uuid.UUID) -> set[str]:
    """Clipes já usados no roteiro (o Short e o longo têm roteiros próprios e podem repetir)."""
    rows = await session.execute(
        select(Asset.source)
        .join(Scene, Scene.resolved_asset_id == Asset.id)
        .where(Scene.script_id == script_id)
    )
    return {str((source or {}).get("external_id", "")) for (source,) in rows.all()} - {""}


def _choose(
    candidates: list[StockCandidate], used: set[str], target_s: float
) -> tuple[StockCandidate, bool] | None:
    fresh = [c for c in candidates if c.external_id not in used]
    if not fresh:
        return None
    long_enough = [c for c in fresh if c.duration_s >= target_s]
    if long_enough:
        return long_enough[0], False
    longest = max(fresh, key=lambda c: c.duration_s)
    return longest, True  # mais curto que a cena: o render repete o clipe (loop)


async def _find(
    provider: StockMediaProvider,
    plan: _Plan,
    used: set[str],
    min_width: int,
) -> tuple[StockCandidate, bool] | None:
    for query in dict.fromkeys([plan.query, _short_query(plan.query)]):
        candidates = await provider.search(query, min_width=min_width, orientation="landscape")
        chosen = _choose(candidates, used, plan.target_s)
        if chosen is not None:
            return chosen
    return None


async def _target_script_id(session: AsyncSession, production: Production, kind: str) -> uuid.UUID:
    """Roteiro cujas cenas serão resolvidas: o atual (longo) ou o último Short (F3-T01)."""
    if kind == "short":
        short_id = await session.scalar(
            select(Script.id)
            .where(Script.production_id == production.id, Script.kind == "short")
            .order_by(Script.version.desc())
            .limit(1)
        )
        if short_id is None:
            raise PermanentError("script.short_missing", "gere o roteiro do Short antes")
        return short_id
    if production.current_script_id is None:
        raise PermanentError("script.not_found", "gere o roteiro antes das mídias")
    return production.current_script_id


async def _inherit_from_long(
    session: AsyncSession, production: Production, scenes: list[Scene]
) -> int:
    """Cena do Short com o mesmo termo de uma cena do roteiro longo já resolvida herda o clipe
    (sem nova busca nem download). Devolve quantas cenas herdaram."""
    if production.current_script_id is None:
        return 0
    long_scenes = (
        (
            await session.execute(
                select(Scene).where(
                    Scene.script_id == production.current_script_id,
                    Scene.resolved_asset_id.is_not(None),
                    Scene.visual_source == "stock",
                )
            )
        )
        .scalars()
        .all()
    )
    by_query = {s.visual_query_en.strip().lower(): s.resolved_asset_id for s in long_scenes}
    inherited = 0
    for scene in scenes:
        asset_id = by_query.get(scene.visual_query_en.strip().lower())
        if (
            asset_id is not None
            and scene.resolved_asset_id is None
            and scene.asset_override_id is None
            and scene.visual_source == "stock"
        ):
            scene.resolved_asset_id = asset_id
            scene.updated_at = utcnow()
            inherited += 1
    return inherited


@job_handler("assets.resolve")
async def resolve_assets(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    production_id = uuid.UUID(str(payload["production_id"]))
    kind = str(payload.get("kind", "long"))
    if kind not in ("long", "short"):
        raise PermanentError("assets.kind_invalid", "tipo de roteiro inválido")
    is_short = kind == "short"
    only = {str(item) for item in payload["scene_ids"]} if payload.get("scene_ids") else None
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)
    # Disco cheio: adia sem gastar tentativa, em vez de gerar mais arquivos (F1-T28).
    async with ctx.session_factory() as session:
        await ensure_space(session, utcnow())

    # 1) leitura
    async with ctx.session_factory() as session:
        production = await session.get(Production, production_id)
        if production is None:
            raise PermanentError("production.not_found", "produção não existe")
        project = await session.get(Project, production.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        script_id = await _target_script_id(session, production, kind)
        scenes = list(
            (
                await session.execute(
                    select(Scene).where(Scene.script_id == script_id).order_by(Scene.position)
                )
            )
            .scalars()
            .all()
        )
        if is_short and await _inherit_from_long(session, production, scenes):
            await session.commit()
        already = sum(1 for s in scenes if s.resolved_asset_id or s.asset_override_id)
        # cenas de IA (imagem, vídeo da cena e regra automática) ganham o job próprio; o resto é
        # stock. Falha da IA numa escolha automática volta a cena para stock (F3-T27).
        dispatch = await dispatch_ai_scenes(session, project, production, scenes, only)
        await session.commit()
        plans = [
            _Plan(s.id, s.position, s.visual_query_en, s.target_duration_s)
            for s in scenes
            if s.resolved_asset_id is None
            and s.asset_override_id is None
            and not s.locked  # cena travada: nada automático (F3-T03)
            and s.visual_source == "stock"
            and s.id not in dispatch.taken
            and (only is None or str(s.id) in only)
        ]
        used = await _used_external_ids(session, script_id)
        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        profile = await build_profile(
            RenderSettings.model_validate(render_values),
            VideoSettings.model_validate(video_values),
        )
        kek = ctx.kek or kek_from_env("")
        # sem cena de stock (tudo é IA ou já está resolvido), não exige chave de banco de mídia
        provider = (
            await ProviderRegistry(
                CredentialService(session, kek), SettingsService(session), allow_fake=ctx.allow_fake
            ).stock(project.id, ctx.session_factory)
            if plans
            else None
        )
        project_id = project.id

    # 2) por cena: busca, baixa, recorta e registra (uma transação por cena)
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="assets-", dir=ctx.storage_root))
    failed: list[str] = []
    resolved = 0
    try:
        for plan in plans:
            if provider is None:  # há plano, então há provedor; só satisfaz o tipo
                raise PermanentError("assets.no_provider", "sem provedor de mídia")
            chosen = await _find(provider, plan, used, profile.width)
            if chosen is None:
                failed.append(f"cena {plan.position + 1}: '{plan.query}'")
                continue
            candidate, loop = chosen
            raw = work_dir / f"raw-{uuid.uuid4().hex}.mp4"
            mezz = work_dir / f"mezz-{uuid.uuid4().hex}.mp4"
            await provider.download(candidate, raw)
            await build_mezzanine(
                raw,
                mezz,
                scene_seconds=plan.target_s,
                width=profile.width,
                height=profile.height,
            )
            await asyncio.to_thread(raw.unlink, True)
            async with ctx.session_factory() as session:
                asset = await ingest(
                    session,
                    storage,
                    project_id,
                    mezz,
                    "video",
                    source={
                        "provider": provider.name,
                        "external_id": candidate.external_id,
                        "url": candidate.page_url,
                        "author": candidate.author,
                        "license": candidate.license,
                        "attribution_required": candidate.attribution_required,
                        "loop": loop,
                    },
                    retention="until_published",
                    delete_source=True,
                )
                scene = await session.get(Scene, plan.scene_id)
                if scene is not None and scene.resolved_asset_id is None:
                    scene.resolved_asset_id = asset.id
                    scene.updated_at = utcnow()
                await session.commit()
            used.add(candidate.external_id)
            resolved += 1
    finally:
        await asyncio.to_thread(shutil.rmtree, work_dir, True)

    if failed:
        raise PermanentError("assets.missing", "sem mídia para: " + "; ".join(failed))
    async with ctx.session_factory() as session:
        if is_short:
            # O Short segue da mídia para a narração (clipes prontos antes do áudio mestre e da
            # timeline 9:16); o storyboard é só do roteiro longo.
            await enqueue(
                session,
                "voice.synthesize",
                {"production_id": str(production_id), "kind": "short"},
                now=utcnow(),
                project_id=project_id,
            )
        else:
            await enqueue(
                session,
                "storyboard.build",
                {"production_id": str(production_id)},
                now=utcnow(),
                project_id=project_id,
            )
        await session.commit()
    return {
        "resolved": resolved,
        "already": already,
        **{k: v for k, v in ai_summary(dispatch).items() if v},
    }

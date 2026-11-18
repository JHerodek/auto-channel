"""Limpeza de disco (F1-T28, passo 2): carrega os fatos, aplica a política e apaga arquivo e linha.

Quem referencia um asset é descoberto pelas tabelas que apontam para ele (render, segmento,
cena, thumbnail, áudio mestre e narração). Sem vínculo, o asset é órfão.
"""

import uuid
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.render_segment import RenderSegment
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.thumbnail import Thumbnail
from autochannel.db.models.voiceover import Voiceover
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.storage.local import LocalStorage
from autochannel.storage.retention import (
    AssetFacts,
    CleanupAction,
    ProductionFacts,
    plan_cleanup,
)
from autochannel.storage.usage import disk_usage


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


async def load_facts(session: AsyncSession) -> tuple[list[AssetFacts], list[ProductionFacts]]:
    productions = [
        ProductionFacts(production_id=pid, status=status, last_activity=_aware(updated))
        for pid, status, updated in (
            await session.execute(select(Production.id, Production.status, Production.updated_at))
        ).all()
    ]
    owners: defaultdict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
    links = [
        select(Render.output_asset_id, Render.production_id).where(
            Render.output_asset_id.is_not(None)
        ),
        select(RenderSegment.asset_id, Render.production_id)
        .join(Render, Render.id == RenderSegment.render_id)
        .where(RenderSegment.asset_id.is_not(None)),
        select(Scene.resolved_asset_id, Script.production_id)
        .join(Script, Script.id == Scene.script_id)
        .where(Scene.resolved_asset_id.is_not(None)),
        select(Scene.poster_asset_id, Script.production_id)
        .join(Script, Script.id == Scene.script_id)
        .where(Scene.poster_asset_id.is_not(None)),
        select(Thumbnail.asset_id, Thumbnail.production_id).where(Thumbnail.asset_id.is_not(None)),
        select(AudioMaster.asset_id, AudioMaster.production_id).where(
            AudioMaster.asset_id.is_not(None)
        ),
        select(Voiceover.audio_asset_id, Voiceover.production_id).where(
            Voiceover.audio_asset_id.is_not(None)
        ),
    ]
    for statement in links:
        for asset_id, production_id in (await session.execute(statement)).all():
            if asset_id is not None and production_id is not None:
                owners[asset_id].add(production_id)
    # A narração é gravada sem `source.role`: o vínculo com `voiceovers` é que a identifica,
    # e a política a mantém (roteiro, narração e metadados nunca saem por inatividade).
    narration_ids = set(
        (
            await session.execute(
                select(Voiceover.audio_asset_id).where(Voiceover.audio_asset_id.is_not(None))
            )
        ).scalars()
    )
    assets = [
        AssetFacts(
            asset_id=asset.id,
            kind=asset.kind,
            role="narration" if asset.id in narration_ids else str(asset.source.get("role", "")),
            retention=asset.retention,
            size_bytes=int(asset.size_bytes),
            productions=frozenset(owners.get(asset.id, set())),
            created_at=_aware(asset.created_at),
        )
        for asset in (await session.execute(select(Asset))).scalars().all()
    ]
    return assets, productions


@dataclass(frozen=True)
class CleanupResult:
    deleted: int
    bytes_freed: int
    reasons: dict[str, int] = field(default_factory=dict)
    dry_run: bool = False


async def apply_plan(
    session: AsyncSession,
    storage: LocalStorage,
    actions: list[CleanupAction],
    *,
    dry_run: bool,
) -> CleanupResult:
    deleted = 0
    freed = 0
    reasons: dict[str, int] = {}
    for action in actions:
        asset = await session.get(Asset, action.asset_id)
        if asset is None:
            continue
        freed += int(asset.size_bytes)
        deleted += 1
        reasons[action.reason] = reasons.get(action.reason, 0) + 1
        if dry_run:
            continue
        await storage.delete(asset.storage_key)
        await session.delete(asset)
    if not dry_run:
        await session.flush()
    return CleanupResult(deleted=deleted, bytes_freed=freed, reasons=reasons, dry_run=dry_run)


@job_handler("storage.cleanup")
async def cleanup_storage(ctx: JobContext, payload: dict[str, object]) -> dict[str, object]:
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)
    now = utcnow()
    async with ctx.session_factory() as session:
        assets, productions = await load_facts(session)
        result = await apply_plan(
            session, storage, plan_cleanup(assets, productions, now), dry_run=False
        )
        usage = await disk_usage(session)
        await session.commit()
    if usage.state != "ok" and ctx.event_bus is not None:
        ctx.event_bus.publish(
            "storage.alert", {"state": usage.state, "percent": usage.percent}, project_id=None
        )
    return {
        "deleted": result.deleted,
        "bytes_freed": result.bytes_freed,
        "reasons": result.reasons,
        "usage_state": usage.state,
    }

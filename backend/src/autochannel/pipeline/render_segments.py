"""Job `render.segment`: renderiza a cena de uma timeline congelada, com cache por `segment_hash`.

Antes de renderizar, procura um segmento com o mesmo hash em **qualquer render do projeto**: se
achar, só liga o registro ao asset existente (o cache atravessa versões). Quando todas as cenas de
um render têm segmento, o render passa a `segments_done`; quem monta é o `render.assemble` (F1-T19).
"""

import asyncio
import shutil
import tempfile
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.brand_kit import BrandKit
from autochannel.db.models.project import Project
from autochannel.db.models.render import Render
from autochannel.db.models.render_segment import RenderSegment
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.jobs.types import Capability
from autochannel.render.captions import Cue, caption_style_from_brand, write_ass
from autochannel.render.ffmpeg.segment import render_segment
from autochannel.render.hashing import segment_hash
from autochannel.render.overlays import localize
from autochannel.render.profile import build_profile
from autochannel.render.scene_spec import SceneSpec
from autochannel.render.timeline import SceneEntry, TextItem
from autochannel.settings.schemas import RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage
from autochannel.storage.usage import ensure_space

FONTS_DIR = Path(__file__).resolve().parents[1] / "render" / "fonts"


async def _upsert_segment(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    render: Render,
    entry: dict[str, Any],
    digest: str,
    asset_id: uuid.UUID,
) -> None:
    scene_id = uuid.UUID(str(entry["scene_id"]))
    row = await session.scalar(
        select(RenderSegment).where(
            RenderSegment.render_id == render.id, RenderSegment.scene_id == scene_id
        )
    )
    now = utcnow()
    if row is None:
        row = RenderSegment(
            project_id=project_id,
            render_id=render.id,
            kind="scene",
            scene_id=scene_id,
            created_at=now,
        )
        session.add(row)
    row.position = int(entry["index"])
    row.frame_count = int(entry["frame_count"])
    row.segment_hash = digest
    row.asset_id = asset_id
    row.status = "done"
    row.updated_at = now
    await session.flush()


async def _mark_segments_done_if_complete(session: AsyncSession, render: Render) -> None:
    expected = len(render.timeline["scenes"])
    done = await session.scalar(
        select(func.count())
        .select_from(RenderSegment)
        .where(
            RenderSegment.render_id == render.id,
            RenderSegment.kind == "scene",
            RenderSegment.status == "done",
        )
    )
    if done == expected and render.status == "pending":
        render.status = "segments_done"
        render.updated_at = utcnow()
        await enqueue(
            session,
            "render.assemble",
            {"render_id": str(render.id)},
            now=render.updated_at,
            project_id=render.project_id,
            required_capability=Capability.FFMPEG,
            idempotency_key=f"render.assemble:{render.id}",
        )


@job_handler("render.segment")
async def render_scene_segment(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    render_id = uuid.UUID(str(payload["render_id"]))
    scene_id = uuid.UUID(str(payload["scene_id"]))
    if ctx.storage_root is None:
        raise PermanentError("storage.not_configured", "raiz do storage não configurada")
    storage = LocalStorage(ctx.storage_root)
    # Disco cheio: adia sem gastar tentativa, em vez de gerar mais arquivos (F1-T28).
    async with ctx.session_factory() as session:
        await ensure_space(session, utcnow())

    # 1) leitura: a cena congelada, o clipe e o perfil
    async with ctx.session_factory() as session:
        render = await session.get(Render, render_id)
        if render is None:
            raise PermanentError("render.not_found", "render não existe")
        project = await session.get(Project, render.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        raw_entry = next(
            (s for s in render.timeline["scenes"] if str(s["scene_id"]) == str(scene_id)), None
        )
        if raw_entry is None:
            raise PermanentError("render.scene_missing", "a cena não está na timeline")
        entry = SceneEntry.model_validate(raw_entry)
        clip = await session.get(Asset, entry.clip.asset_id)
        if clip is None:
            raise PermanentError("render.clip_missing", "o clipe da cena sumiu")
        render_values = (await SettingsService(session).resolve_for("render")).values
        video_values = (await SettingsService(session).resolve_for("video", project.id)).values
        video_settings = VideoSettings.model_validate(video_values)
        profile = await build_profile(RenderSettings.model_validate(render_values), video_settings)
        # O formato da timeline (16:9 ou 9:16, F3-T01) manda no tamanho do segmento.
        tl_profile = render.timeline["profile"]
        profile = replace(profile, width=int(tl_profile["width"]), height=int(tl_profile["height"]))
        vertical_mode = video_settings.vertical_mode if profile.height > profile.width else None
        # textos sobrepostos (F3-T12): só os cortes que caem nesta cena, em tempo local
        overlays = tuple(
            localize(
                [TextItem.model_validate(t) for t in render.timeline.get("texts", [])],
                entry.start_frame,
                entry.frame_count,
                profile.fps,
            )
        )
        spec = SceneSpec.from_entry(
            entry,
            clip_sha256=clip.sha256,
            clip_path=storage.local_path(clip.storage_key),
            clip_duration_s=float(clip.duration_s or 0.0),
            fps=profile.fps,
            overlays=overlays,
        )
        kit = await session.scalar(select(BrandKit).where(BrandKit.project_id == project.id))
        caption_style = caption_style_from_brand(
            kit.colors if kit else None, kit.fonts if kit else None
        )
        digest = segment_hash(spec, profile, caption_style, vertical_mode)
        project_id = project.id

    # 2) cache entre renders do projeto: mesmo hash, segmento pronto
    async with ctx.session_factory() as session:
        cached_asset = await session.scalar(
            select(RenderSegment.asset_id)
            .where(
                RenderSegment.project_id == project_id,
                RenderSegment.segment_hash == digest,
                RenderSegment.status == "done",
                RenderSegment.asset_id.is_not(None),
            )
            .limit(1)
        )
        if cached_asset is not None:
            render = await session.get(Render, render_id)
            if render is None:
                raise PermanentError("render.not_found", "render não existe")
            await _upsert_segment(
                session,
                project_id=project_id,
                render=render,
                entry=raw_entry,
                digest=digest,
                asset_id=cached_asset,
            )
            await _mark_segments_done_if_complete(session, render)
            await session.commit()
            return {"cached": True, "segment_hash": digest}

    # 3) renderiza, confere os quadros e grava o segmento
    ctx.storage_root.mkdir(parents=True, exist_ok=True)
    work_dir = Path(tempfile.mkdtemp(prefix="segment-", dir=ctx.storage_root))
    try:
        out = work_dir / f"segment-{uuid.uuid4().hex}.mp4"
        ass_path: Path | None = None
        if spec.captions or spec.overlays:
            ass_path = work_dir / f"captions-{uuid.uuid4().hex}.ass"
            cues = [Cue(c.start_s, c.end_s, c.text) for c in spec.captions]
            ass_path.write_text(
                write_ass(cues, profile, caption_style, overlays=spec.overlays),
                encoding="utf-8",
            )
        await render_segment(
            spec, profile, out, ass=ass_path, fonts_dir=FONTS_DIR, vertical_mode=vertical_mode
        )
        async with ctx.session_factory() as session:
            asset = await ingest(
                session,
                storage,
                project_id,
                out,
                "segment",
                source={"role": "segment", "segment_hash": digest},
                retention="until_published",
                delete_source=True,
                duration_s=spec.frame_count / profile.fps,
                width=profile.width,
                height=profile.height,
            )
            render = await session.get(Render, render_id)
            if render is None:
                raise PermanentError("render.not_found", "render não existe")
            await _upsert_segment(
                session,
                project_id=project_id,
                render=render,
                entry=raw_entry,
                digest=digest,
                asset_id=asset.id,
            )
            await _mark_segments_done_if_complete(session, render)
            await session.commit()
            asset_id = asset.id
    finally:
        await asyncio.to_thread(shutil.rmtree, work_dir, True)
    return {"cached": False, "segment_hash": digest, "asset_id": str(asset_id)}

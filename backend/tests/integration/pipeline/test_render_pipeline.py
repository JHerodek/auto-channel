"""Render completo com FFmpeg real (F1-T19): 3 cenas → segmentos → MP4 → produção em REVIEW."""

import hashlib
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import (
    FRAMES,
    NOW,
    _ctx,
    _setup,
    engine,  # noqa: F401  (fixture reutilizada)
)

from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.pipeline import render_assemble
from autochannel.pipeline import render_segments as segment_job
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import count_frames

FPS = 30


async def _master_audio(root: Path, seconds: float) -> tuple[str, str]:
    path = root / "storage" / "audio" / "master.flac"
    path.parent.mkdir(parents=True, exist_ok=True)
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r=48000:cl=stereo:d={seconds}",
            str(path),
        ],
        timeout_s=120,
    )
    return "audio/master.flac", hashlib.sha256(path.read_bytes()).hexdigest()


async def test_three_scenes_assemble_into_a_review_ready_render(
    engine: AsyncEngine,  # noqa: F811  (fixture importada de test_render_segments_job)
    tmp_path: Path,
) -> None:
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
    project_id, render_id, scene_ids, _ = await _setup(factory, tmp_path)
    ctx = _ctx(factory, project_id, tmp_path)
    total_frames = 3 * FRAMES
    for scene_id in scene_ids:
        await segment_job.render_scene_segment(
            ctx, {"render_id": str(render_id), "scene_id": str(scene_id)}
        )

    # Áudio mestre com a duração exata da timeline, registrado como asset e ligado ao render.
    key, sha = await _master_audio(tmp_path, total_frames / FPS)
    async with factory() as session:
        audio = Asset(
            id=uuid.uuid4(),
            project_id=project_id,
            kind="audio",
            storage_key=key,
            mime="audio/flac",
            size_bytes=1,
            sha256=sha,
            duration_s=total_frames / FPS,
            retention="until_published",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(audio)
        await session.flush()
        render = await session.get(Render, render_id)
        assert render is not None
        timeline = dict(render.timeline)
        timeline["audio"] = {**timeline["audio"], "asset_id": str(audio.id)}
        render.timeline = timeline
        await session.commit()

    result = await render_assemble.assemble_render(ctx, {"render_id": str(render_id)})

    assert result["cached"] is False
    async with factory() as session:
        render = await session.get(Render, render_id)
        production = (await session.execute(select(Production))).scalars().first()
        assert render is not None
        assert production is not None
        assert render.status == "done"
        assert render.output_asset_id is not None
        output = await session.get(Asset, render.output_asset_id)
        assert output is not None
        assert output.kind == "render"
        assert production.status == "REVIEW"
    assert ctx.storage_root is not None
    output_path = ctx.storage_root / output.storage_key
    assert await count_frames(output_path) == total_frames

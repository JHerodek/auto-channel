"""Montagem com junções, com FFmpeg real (F3-T13, passo 5): quadros e áudio sem desvio."""

import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_pipeline import _master_audio
from tests.integration.pipeline.test_render_segments_job import (
    FRAMES,
    NOW,
    _ctx,
    _setup,
    engine,  # noqa: F401  (fixture reutilizada)
)

from autochannel.db.models.asset import Asset
from autochannel.db.models.render import Render
from autochannel.db.models.render_segment import RenderSegment
from autochannel.pipeline import render_assemble
from autochannel.pipeline import render_segments as segment_job
from autochannel.render.ffmpeg.run import ffprobe_json
from autochannel.render.ffmpeg.segment import count_frames
from autochannel.render.junctions import JunctionPiece, ScenePiece, build_montage
from autochannel.render.timeline import Timeline, Transition

FPS = 30
TOTAL = 3 * FRAMES


async def test_two_fades_keep_frames_and_audio_in_sync(
    engine: AsyncEngine,  # noqa: F811  (fixture importada de test_render_segments_job)
    tmp_path: Path,
) -> None:
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(engine, expire_on_commit=False)
    project_id, render_id, _, _ = await _setup(factory, tmp_path)
    ctx = _ctx(factory, project_id, tmp_path)
    key, sha = await _master_audio(tmp_path, TOTAL / FPS)

    # Fade de 0,5 s (16 quadros, par) entre as cenas 1→2 e 2→3, e o áudio mestre do tamanho certo.
    async with factory() as session:
        render = await session.get(Render, render_id)
        assert render is not None
        timeline = Timeline.model_validate(render.timeline)
        fade = Transition(kind="fade", duration_s=0.5)
        scenes = [
            timeline.scenes[0].model_copy(update={"transition_out": fade}),
            timeline.scenes[1].model_copy(update={"transition_out": fade}),
            timeline.scenes[2],
        ]
        audio = Asset(
            id=uuid.uuid4(),
            project_id=project_id,
            kind="audio",
            storage_key=key,
            mime="audio/flac",
            size_bytes=1,
            sha256=sha,
            duration_s=TOTAL / FPS,
            retention="until_published",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(audio)
        await session.flush()
        new_timeline = timeline.model_copy(
            update={
                "scenes": scenes,
                "audio": timeline.audio.model_copy(update={"asset_id": audio.id}),
            }
        )
        render.timeline = new_timeline.model_dump(mode="json")
        await session.commit()

    pieces = build_montage(new_timeline)
    assert [piece.frame_count for piece in pieces] == [39, 16, 31, 16, 39]
    assert sum(piece.frame_count for piece in pieces) == TOTAL
    assert isinstance(pieces[0], ScenePiece)
    assert isinstance(pieces[1], JunctionPiece)

    for position, piece in enumerate(pieces):
        if isinstance(piece, JunctionPiece):
            payload = {
                "render_id": str(render_id),
                "scene_id": str(piece.from_scene_id),
                "position": position,
                "kind": "junction",
                "to_scene_id": str(piece.to_scene_id),
            }
        else:
            payload = {
                "render_id": str(render_id),
                "scene_id": str(piece.scene_id),
                "position": position,
            }
        await segment_job.render_scene_segment(ctx, payload)

    result = await render_assemble.assemble_render(ctx, {"render_id": str(render_id)})
    assert result["cached"] is False

    async with factory() as session:
        render = await session.get(Render, render_id)
        assert render is not None
        assert render.output_asset_id is not None
        output = await session.get(Asset, render.output_asset_id)
        rows = (
            (
                await session.execute(
                    select(RenderSegment)
                    .where(RenderSegment.render_id == render_id)
                    .order_by(RenderSegment.position)
                )
            )
            .scalars()
            .all()
        )
    assert output is not None
    assert ctx.storage_root is not None
    output_path = ctx.storage_root / output.storage_key

    # Quadros: o vídeo final tem exatamente o total da timeline.
    assert await count_frames(output_path) == TOTAL
    # Sem desvio: vídeo e áudio com a mesma duração (±1 quadro).
    probe = await ffprobe_json(output_path)
    durations = {s["codec_type"]: float(s["duration"]) for s in probe["streams"] if "duration" in s}
    assert abs(durations["video"] - TOTAL / FPS) <= 1 / FPS
    assert abs(durations["audio"] - durations["video"]) <= 1 / FPS
    # Segmentos: 3 cenas aparadas e 2 junções, na ordem da montagem.
    assert [(row.kind, row.frame_count) for row in rows] == [
        ("scene", 39),
        ("junction", 16),
        ("scene", 31),
        ("junction", 16),
        ("scene", 39),
    ]

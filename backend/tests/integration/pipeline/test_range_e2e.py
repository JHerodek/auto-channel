"""E2E da prévia fiel (F3-T21): banco, jobs e FFmpeg reais, sem mocks de mídia.

Um rascunho de três clipes passa pelos jobs de verdade: `timeline.build` (render final e trecho),
`render.segment` (cada peça, lida da tabela `jobs`) e `render.assemble`. O trecho de 1 s a 2 s
tem de bater com os mesmos quadros do render final, com PSNR média >= 40 dB (tolerância visual).
"""

import re
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_timeline_build import _draft_for, _master_follows

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.render_segment import RenderSegment
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.timeline_draft import TimelineDraft
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import timeline as timeline_job
from autochannel.pipeline.render_assemble import assemble_render
from autochannel.pipeline.render_segments import render_scene_segment
from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.render.ffmpeg.segment import count_frames
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
FPS = 30
CLIP_FRAMES = 90  # 3 s por clipe
MIN_PSNR_DB = 40.0
SOURCES = [
    "testsrc=size=640x360:rate=30:duration=3",
    "smptebars=size=640x360:rate=30:duration=3",
    "rgbtestsrc=size=640x360:rate=30:duration=3",
]


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "e2e.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _lavfi(path: Path, source: str, *, extra: list[str]) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            source,
            *extra,
            str(path),
        ],
        timeout_s=300,
    )


async def _setup(
    factory: async_sessionmaker[AsyncSession], root: Path
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Projeto, produção, roteiro de três cenas com clipes reais e áudio mestre real (9 s)."""
    storage = LocalStorage(root / "storage")
    work = root / "media"
    work.mkdir()
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PRODUCING",
                target_duration_s=9.0,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Script(
                id=script_id,
                project_id=project.id,
                production_id=production_id,
                version=1,
                kind="long",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        clip_ids: list[uuid.UUID] = []
        for index, source in enumerate(SOURCES):
            path = work / f"clip{index}.mp4"
            await _lavfi(path, source, extra=["-pix_fmt", "yuv420p"])
            clip = await ingest(session, storage, project.id, path, "video")
            clip_ids.append(clip.id)
            session.add(
                Scene(
                    id=uuid.uuid4(),
                    project_id=project.id,
                    script_id=script_id,
                    position=index,
                    section="body",
                    narration_text="Uma narração suficientemente longa.",
                    target_duration_s=3.0,
                    resolved_asset_id=clip.id,
                    content_hash=f"h{index}",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        await session.flush()
        master_path = work / "master.wav"
        await _lavfi(master_path, "sine=frequency=440:duration=9", extra=[])
        master = await ingest(session, storage, project.id, master_path, "audio")
        voiceover = Voiceover(
            id=uuid.uuid4(),
            project_id=project.id,
            production_id=production_id,
            script_id=script_id,
            provider="fake",
            scene_audio=[],
            word_timings=[],
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(voiceover)
        await session.flush()
        session.add(
            AudioMaster(
                project_id=project.id,
                production_id=production_id,
                variant="long_16x9",
                voiceover_id=voiceover.id,
                asset_id=master.id,
                duration_s=9.0,
                scene_boundaries=[
                    {"scene_id": str(scene), "start_s": start, "end_s": start + 3.0}
                    for scene, start in zip(
                        await _scene_ids(session, script_id), (0.0, 3.0, 6.0), strict=True
                    )
                ],
                created_at=NOW,
                updated_at=NOW,
            )
        )
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id, script_id


async def _scene_ids(session: AsyncSession, script_id: uuid.UUID) -> list[uuid.UUID]:
    rows = await session.scalars(
        select(Scene.id).where(Scene.script_id == script_id).order_by(Scene.position)
    )
    return list(rows)


def _ctx(
    factory: async_sessionmaker[AsyncSession], job_type: str, project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        job_type,
        "e2e",
        factory,
        project_id=project_id,
        storage_root=root / "storage",
    )


async def _drain_render(
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    render_id: uuid.UUID,
    root: Path,
) -> None:
    """Executa as peças (`render.segment`) enfileiradas para o render e depois a montagem."""
    async with factory() as session:
        jobs = (
            await session.scalars(
                select(Job).where(Job.type == "render.segment", Job.project_id == project_id)
            )
        ).all()
        payloads: list[dict[str, Any]] = [
            dict(job.payload) for job in jobs if job.payload.get("render_id") == str(render_id)
        ]
    assert payloads, "o build não enfileirou peças de render"
    for payload in sorted(payloads, key=lambda p: int(p["position"])):
        await render_scene_segment(_ctx(factory, "render.segment", project_id, root), payload)
    await assemble_render(
        _ctx(factory, "render.assemble", project_id, root), {"render_id": str(render_id)}
    )


async def _render_row(factory: async_sessionmaker[AsyncSession], variant: str) -> Render:
    async with factory() as session:
        render = await session.scalar(
            select(Render).where(Render.variant == variant).order_by(Render.created_at.desc())
        )
    assert render is not None
    return render


async def _output_path(
    factory: async_sessionmaker[AsyncSession], render: Render, root: Path
) -> Path:
    async with factory() as session:
        current = await session.get(Render, render.id)
        assert current is not None
        assert current.status == "done", current.status
        assert current.output_asset_id is not None
        asset = await session.get(Asset, current.output_asset_id)
        assert asset is not None
        return LocalStorage(root / "storage").local_path(asset.storage_key)


async def test_range_render_matches_the_final_render_frame_by_frame(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    draft_id = await _draft_for(factory, project_id, production_id, [CLIP_FRAMES] * 3)

    # render final da edição inteira
    await timeline_job.build_timeline(
        _ctx(factory, "timeline.build", project_id, tmp_path),
        {"production_id": str(production_id), "draft_id": str(draft_id)},
    )
    final = await _render_row(factory, "long_16x9")
    await _drain_render(factory, project_id, final.id, tmp_path)
    final_file = await _output_path(factory, final, tmp_path)

    # trecho de 1 s a 2 s (frames 30 a 60) do mesmo rascunho
    await timeline_job.build_timeline(
        _ctx(factory, "timeline.build", project_id, tmp_path),
        {
            "production_id": str(production_id),
            "draft_id": str(draft_id),
            "range": {"start_frame": 30, "end_frame": 60},
        },
    )
    rng = await _render_row(factory, "range")
    await _drain_render(factory, project_id, rng.id, tmp_path)
    range_file = await _output_path(factory, rng, tmp_path)

    probe = await ffprobe_json(range_file)
    video = next(s for s in probe["streams"] if s["codec_type"] == "video")
    assert int(video["nb_frames"]) == 30
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert abs(float(audio["duration"]) - 1.0) <= 1 / FPS

    # PSNR quadro a quadro: frames 30..59 do final contra os 30 quadros do trecho
    stats = tmp_path / "psnr.log"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(final_file),
            "-i",
            str(range_file),
            "-filter_complex",
            f"[0:v]trim=start_frame=30:end_frame=60,setpts=PTS-STARTPTS[a];"
            f"[1:v]setpts=PTS-STARTPTS[b];[a][b]psnr=stats_file='"
            f"{stats.as_posix().replace(':', r'\:')}'",
            "-f",
            "null",
            "-",
        ],
        timeout_s=600,
    )
    values = [
        min(float(m), 100.0)  # quadro idêntico sai como `inf`
        for m in re.findall(r"psnr_avg:(\S+)", stats.read_text(encoding="utf-8"))
    ]
    assert len(values) == 30, f"esperava 30 quadros comparados, veio {len(values)}"
    assert sum(values) / len(values) >= MIN_PSNR_DB


async def _with_transition(
    factory: async_sessionmaker[AsyncSession],
    draft_id: uuid.UUID,
    from_clip: str,
    to_clip: str,
    frames: int,
) -> None:
    """Põe uma transição no rascunho, como o editor faria (F3-T13/T21). A transição entra na
    mixagem (crossfade da narração), então o mestre é dado como remontado depois dela."""
    async with factory() as session:
        draft = await session.get(TimelineDraft, draft_id)
        assert draft is not None
        document = dict(draft.document)
        document["transitions"] = [
            {
                "id": "x1",
                "from_clip": from_clip,
                "to_clip": to_clip,
                "kind": "fade",
                "frame_count": frames,
            }
        ]
        draft.document = document
        await session.commit()
    await _master_follows(factory, draft_id)


async def test_range_across_a_transition_matches_the_final_frame_by_frame(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Transição de 16 quadros na fronteira 90 (c1/c2); o trecho 85-125 a corta de cada lado.
    O trecho é montado inteiro (widened) e cortado de volta: tem de bater com o final."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    draft_id = await _draft_for(factory, project_id, production_id, [CLIP_FRAMES] * 3)
    await _with_transition(factory, draft_id, "c1", "c2", 16)

    await timeline_job.build_timeline(
        _ctx(factory, "timeline.build", project_id, tmp_path),
        {"production_id": str(production_id), "draft_id": str(draft_id)},
    )
    final = await _render_row(factory, "long_16x9")
    await _drain_render(factory, project_id, final.id, tmp_path)
    final_file = await _output_path(factory, final, tmp_path)

    start, end = 85, 125
    await timeline_job.build_timeline(
        _ctx(factory, "timeline.build", project_id, tmp_path),
        {
            "production_id": str(production_id),
            "draft_id": str(draft_id),
            "range": {"start_frame": start, "end_frame": end},
        },
    )
    rng = await _render_row(factory, "range")
    cut = rng.timeline["video_cut"]  # alargado: 90 - 32 = 58
    assert (cut["offset_frames"], cut["frames"]) == (27, 40)
    assert "libx264" in cut["encode_args"]  # o encoder do perfil que montou os segmentos
    await _drain_render(factory, project_id, rng.id, tmp_path)
    range_file = await _output_path(factory, rng, tmp_path)

    assert await count_frames(range_file) == end - start
    stats = tmp_path / "psnr.log"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(final_file),
            "-i",
            str(range_file),
            "-filter_complex",
            f"[0:v]trim=start_frame={start}:end_frame={end},setpts=PTS-STARTPTS[a];"
            f"[1:v]setpts=PTS-STARTPTS[b];[a][b]psnr=stats_file='"
            f"{stats.as_posix().replace(':', r'\:')}'",
            "-f",
            "null",
            "-",
        ],
        timeout_s=600,
    )
    values = [
        min(float(m), 100.0)  # quadro idêntico sai como `inf`
        for m in re.findall(r"psnr_avg:(\S+)", stats.read_text(encoding="utf-8"))
    ]
    assert len(values) == end - start
    assert sum(values) / len(values) >= MIN_PSNR_DB


async def test_a_new_range_removes_the_previous_range_file(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Só o último trecho da produção fica no disco; o anterior perde o MP4 (F3-T21)."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    draft_id = await _draft_for(factory, project_id, production_id, [CLIP_FRAMES] * 3)

    previous_file: Path | None = None
    for start, end in [(0, 60), (60, 120)]:
        await timeline_job.build_timeline(
            _ctx(factory, "timeline.build", project_id, tmp_path),
            {
                "production_id": str(production_id),
                "draft_id": str(draft_id),
                "range": {"start_frame": start, "end_frame": end},
            },
        )
        rng = await _render_row(factory, "range")
        if previous_file is None:
            await _drain_render(factory, project_id, rng.id, tmp_path)
            previous_file = await _output_path(factory, rng, tmp_path)
            assert previous_file.exists()
        else:
            await _drain_render(factory, project_id, rng.id, tmp_path)

    assert previous_file is not None
    assert not previous_file.exists()
    async with factory() as session:
        renders = (await session.scalars(select(Render).where(Render.variant == "range"))).all()
    assert sorted(render.output_asset_id is not None for render in renders) == [False, True]


async def test_plan_and_junction_job_compute_the_same_junction_hash(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Paridade: o hash que o plano (`plan_render`) espera para J é o que o job `render.segment`
    grava. Se divergirem, o segundo build re-renderiza a junção em vez de achá-la no cache."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    draft_id = await _draft_for(factory, project_id, production_id, [CLIP_FRAMES] * 3)
    await _with_transition(factory, draft_id, "c1", "c2", 16)
    payload = {"production_id": str(production_id), "draft_id": str(draft_id)}

    await timeline_job.build_timeline(
        _ctx(factory, "timeline.build", project_id, tmp_path), payload
    )
    first = await _render_row(factory, "long_16x9")
    await _drain_render(factory, project_id, first.id, tmp_path)
    await timeline_job.build_timeline(
        _ctx(factory, "timeline.build", project_id, tmp_path), payload
    )

    async with factory() as session:
        second = await session.scalar(
            select(Render).where(Render.variant == "long_16x9").order_by(Render.version.desc())
        )
        assert second is not None
        assert second.id != first.id
        rows = (
            await session.scalars(select(RenderSegment).where(RenderSegment.render_id == second.id))
        ).all()
        stored = {
            row.segment_hash
            for row in (
                await session.scalars(
                    select(RenderSegment).where(
                        RenderSegment.render_id == first.id, RenderSegment.kind == "junction"
                    )
                )
            ).all()
        }
    junctions = [row for row in rows if row.kind == "junction"]
    assert len(junctions) == 1
    assert {row.segment_hash for row in junctions} == stored  # o mesmo hash dos dois lados
    assert all(row.status == "done" for row in rows)  # tudo do cache: nada a re-renderizar

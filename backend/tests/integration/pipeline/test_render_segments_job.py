import hashlib
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.brand_kit import BrandKit
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.render_segment import RenderSegment
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import render_segments as segment_job
from autochannel.render.captions import write_ass
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import render_segment
from autochannel.render.timeline import (
    Caption,
    Clip,
    SceneEntry,
    Timeline,
    TimelineAudio,
    TimelineProfile,
)

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
FRAMES = 47  # cada cena; começam em 0, 47 e 94
SOURCES = [
    "testsrc=size=640x360:rate=30:duration=2",
    "color=c=red:size=640x360:rate=30:duration=2",
    "color=c=blue:size=640x360:rate=30:duration=2",
]


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "segments.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _clip(root: Path, key: str, source: str) -> tuple[str, float]:
    path = root / "storage" / key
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
            source,
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout_s=120,
    )
    return hashlib.sha256(path.read_bytes()).hexdigest(), 2.0


async def _asset(
    session: AsyncSession, project_id: uuid.UUID, root: Path, key: str, source: str, position: int
) -> Asset:
    sha, seconds = await _clip(root, key, source)
    asset = Asset(
        id=uuid.uuid4(),
        project_id=project_id,
        kind="video",
        storage_key=key,
        mime="video/mp4",
        size_bytes=1,
        sha256=sha,
        duration_s=seconds,
        retention="until_published",
        created_at=NOW,
        updated_at=NOW,
    )
    session.add(asset)
    await session.flush()
    return asset


async def _setup(
    factory: async_sessionmaker[AsyncSession], root: Path
) -> tuple[uuid.UUID, uuid.UUID, list[uuid.UUID], list[uuid.UUID]]:
    """Produção com 3 cenas e um render v1. Devolve (projeto, render, cenas, clipes)."""
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PRODUCING",
                target_duration_s=6.0,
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
                content={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        scene_ids: list[uuid.UUID] = []
        clip_ids: list[uuid.UUID] = []
        for position, source in enumerate(SOURCES):
            scene_id = uuid.uuid4()
            scene_ids.append(scene_id)
            session.add(
                Scene(
                    id=scene_id,
                    project_id=project.id,
                    script_id=script_id,
                    position=position,
                    section="body",
                    narration_text="Uma narração suficientemente longa.",
                    target_duration_s=FRAMES / 30,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            clip = await _asset(
                session, project.id, root, f"clips/{position}.mp4", source, position
            )
            clip_ids.append(clip.id)
        await session.flush()
        render_id = uuid.uuid4()
        timeline = _timeline(scene_ids, clip_ids)
        session.add(
            Render(
                id=render_id,
                project_id=project.id,
                production_id=production_id,
                variant="long_16x9",
                version=1,
                timeline=timeline.model_dump(mode="json"),
                timeline_hash="0" * 64,
                status="pending",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return project.id, render_id, scene_ids, clip_ids


def _timeline(
    scene_ids: list[uuid.UUID], clip_ids: list[uuid.UUID], *, caption: str | None = None
) -> Timeline:
    entries = [
        SceneEntry(
            scene_id=scene_id,
            index=index,
            start_frame=index * FRAMES,
            frame_count=FRAMES,
            clip=Clip(asset_id=clip_id, in_s=0.0, motion="fit"),
            captions=[Caption(start_s=0.0, end_s=1.0, text=caption)] if caption else [],
        )
        for index, (scene_id, clip_id) in enumerate(zip(scene_ids, clip_ids, strict=True))
    ]
    return Timeline(
        profile=TimelineProfile(width=1280, height=720, fps=30),
        audio=TimelineAudio(asset_id=uuid.uuid4(), duration_s=len(entries) * FRAMES / 30),
        scenes=entries,
        total_frames=len(entries) * FRAMES,
    )


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        "render.segment",
        "test",
        factory,
        project_id=project_id,
        allow_fake=True,
        storage_root=root / "storage",
    )


def _count_renders(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    original = render_segment

    async def counting(*args: object, **kwargs: object) -> None:
        calls.append(1)
        await original(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(segment_job, "render_segment", counting)
    return calls


async def test_three_scenes_render_once_each_and_the_render_is_complete(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, render_id, scene_ids, _ = await _setup(factory, tmp_path)
    calls = _count_renders(monkeypatch)
    ctx = _ctx(factory, project_id, tmp_path)

    results = [
        await segment_job.render_scene_segment(
            ctx, {"render_id": str(render_id), "scene_id": str(scene_id)}
        )
        for scene_id in scene_ids
    ]

    assert [r["cached"] for r in results] == [False, False, False]
    assert len(calls) == 3
    async with factory() as session:
        done = await session.scalar(
            select(func.count()).select_from(RenderSegment).where(RenderSegment.status == "done")
        )
        render = await session.get(Render, render_id)
    assert done == 3
    assert render is not None
    assert render.status == "segments_done"


async def test_rerunning_renders_nothing_because_of_the_cache(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, render_id, scene_ids, _ = await _setup(factory, tmp_path)
    calls = _count_renders(monkeypatch)
    ctx = _ctx(factory, project_id, tmp_path)
    for scene_id in scene_ids:
        await segment_job.render_scene_segment(
            ctx, {"render_id": str(render_id), "scene_id": str(scene_id)}
        )
    before = len(calls)

    results = [
        await segment_job.render_scene_segment(
            ctx, {"render_id": str(render_id), "scene_id": str(scene_id)}
        )
        for scene_id in scene_ids
    ]

    assert all(r["cached"] for r in results)
    assert len(calls) == before


async def test_a_new_version_only_renders_the_changed_scene(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, render_v1, scene_ids, clip_ids = await _setup(factory, tmp_path)
    calls = _count_renders(monkeypatch)
    ctx = _ctx(factory, project_id, tmp_path)
    for scene_id in scene_ids:
        await segment_job.render_scene_segment(
            ctx, {"render_id": str(render_v1), "scene_id": str(scene_id)}
        )
    before = len(calls)

    # versão 2: a cena do meio troca de clipe; as outras ficam iguais
    async with factory() as session:
        production = (await session.execute(select(Production))).scalars().first()
        assert production is not None
        new_clip = await _asset(
            session,
            project_id,
            tmp_path,
            "clips/changed.mp4",
            "color=c=green:size=640x360:rate=30:duration=2",
            1,
        )
        clips = list(clip_ids)
        clips[1] = new_clip.id
        render_v2 = uuid.uuid4()
        session.add(
            Render(
                id=render_v2,
                project_id=project_id,
                production_id=production.id,
                variant="long_16x9",
                version=2,
                timeline=_timeline(scene_ids, clips).model_dump(mode="json"),
                timeline_hash="1" * 64,
                status="pending",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()

    results = [
        await segment_job.render_scene_segment(
            ctx, {"render_id": str(render_v2), "scene_id": str(scene_id)}
        )
        for scene_id in scene_ids
    ]

    assert [r["cached"] for r in results] == [True, False, True]
    assert len(calls) == before + 1


async def _set_brand(
    factory: async_sessionmaker[AsyncSession],
    project_id: uuid.UUID,
    colors: dict[str, str],
    fonts: dict[str, str],
) -> None:
    async with factory() as session:
        kit = await session.scalar(select(BrandKit).where(BrandKit.project_id == project_id))
        if kit is None:
            kit = BrandKit(project_id=project_id, created_at=NOW, updated_at=NOW)
            session.add(kit)
        kit.colors = colors
        kit.fonts = fonts
        await session.commit()


async def test_brand_kit_style_is_burned_in_and_versions_the_segment_hash(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, render_id, scene_ids, clip_ids = await _setup(factory, tmp_path)
    async with factory() as session:
        render = await session.get(Render, render_id)
        assert render is not None
        render.timeline = _timeline(scene_ids, clip_ids, caption="Olá {mundo}").model_dump(
            mode="json"
        )
        await session.commit()
    written: list[str] = []
    original_write = write_ass

    def spy(*args: object, **kwargs: object) -> str:
        text = original_write(*args, **kwargs)  # type: ignore[arg-type]
        written.append(text)
        return text

    monkeypatch.setattr(segment_job, "write_ass", spy)
    calls = _count_renders(monkeypatch)
    ctx = _ctx(factory, project_id, tmp_path)
    payload = {"render_id": str(render_id), "scene_id": str(scene_ids[0])}

    # sem brand kit: estilo padrão
    first = await segment_job.render_scene_segment(ctx, payload)
    assert first["cached"] is False
    assert "Style: Default,Inter,42,&H00FFFFFF," in written[-1]

    # mesma entrada: cache
    assert (await segment_job.render_scene_segment(ctx, payload))["cached"] is True

    # brand kit com cor e fonte inexistente: hash novo, renderiza, FFmpeg não quebra
    await _set_brand(
        factory, project_id, {"text": "#ff0000"}, {"caption": "Fonte Que Nao Existe 123"}
    )
    second = await segment_job.render_scene_segment(ctx, payload)
    assert second["cached"] is False
    assert second["segment_hash"] != first["segment_hash"]
    assert "Style: Default,Fonte Que Nao Existe 123,42,&H000000FF," in written[-1]
    assert "Olá \\{mundo\\}" in written[-1]
    assert len(calls) == 2

    # brand kit repetido: cache do segmento com o estilo da marca
    assert (await segment_job.render_scene_segment(ctx, payload))["cached"] is True

    # voltar ao padrão (cor inválida e fonte com sintaxe ASS): cai no hash do estilo padrão
    # (a linha do segmento da cena foi sobrescrita pela da marca, então renderiza de novo)
    await _set_brand(factory, project_id, {"text": "red"}, {"caption": "A,1,&H0"})
    back = await segment_job.render_scene_segment(ctx, payload)
    assert back["segment_hash"] == first["segment_hash"]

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
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import timeline as timeline_job

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
# fronteiras medidas do áudio mestre (fps 30): quadros 0, 102, 213, 300
BOUNDARIES = [(0.0, 3.4), (3.4, 7.1), (7.1, 10.0)]


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "timeline.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _setup(
    factory: async_sessionmaker[AsyncSession], *, last_clip_kind: str = "video"
) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PRODUCING",
                target_duration_s=10.0,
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
        for position in range(len(BOUNDARIES)):
            clip = Asset(
                id=uuid.uuid4(),
                project_id=project.id,
                kind=last_clip_kind if position == len(BOUNDARIES) - 1 else "video",
                storage_key=f"clips/{position}",
                mime="video/mp4",
                size_bytes=1,
                sha256=f"{position}" * 64,
                duration_s=5.0,
                retention="until_published",
                created_at=NOW,
                updated_at=NOW,
            )
            session.add(clip)
            await session.flush()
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
                    target_duration_s=3.0,
                    resolved_asset_id=clip.id,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        await session.flush()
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
        audio = Asset(
            id=uuid.uuid4(),
            project_id=project.id,
            kind="audio",
            storage_key="audio/master.wav",
            mime="audio/wav",
            size_bytes=1,
            sha256="f" * 64,
            duration_s=10.0,
            retention="permanent",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(audio)
        await session.flush()
        session.add(
            AudioMaster(
                project_id=project.id,
                production_id=production_id,
                variant="long_16x9",
                voiceover_id=voiceover.id,
                asset_id=audio.id,
                duration_s=10.0,
                scene_boundaries=[
                    {"scene_id": str(scene_id), "start_s": start, "end_s": end}
                    for scene_id, (start, end) in zip(scene_ids, BOUNDARIES, strict=True)
                ],
                created_at=NOW,
                updated_at=NOW,
            )
        )
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        "timeline.build",
        "test",
        factory,
        project_id=project_id,
        storage_root=root / "storage",
    )


async def test_build_freezes_a_timeline_on_the_measured_grid(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)

    result = await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["scenes"] == 3
    assert result["total_frames"] == 300
    async with factory() as session:
        render = await session.scalar(select(Render))
        segments = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "render.segment")
        )
    assert render is not None
    assert render.status == "pending"
    assert render.version == 1
    counts = [scene["frame_count"] for scene in render.timeline["scenes"]]
    assert counts == [102, 111, 87]
    assert sum(counts) == render.timeline["total_frames"] == 300
    assert len(render.timeline_hash) == 64
    assert segments == 3


async def test_image_clip_gets_ken_burns_motion(engine: AsyncEngine, tmp_path: Path) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory, last_clip_kind="image")

    await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    async with factory() as session:
        render = await session.scalar(select(Render))
    assert render is not None
    motions = [scene["clip"]["motion"] for scene in render.timeline["scenes"]]
    assert motions == ["fit", "fit", "ken_burns"]

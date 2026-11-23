import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import timeline as timeline_job

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
# Short de 4 cenas: fronteiras medidas no áudio mestre do Short (fps 30).
SHORT_BOUNDARIES = [(0.0, 3.0), (3.0, 6.0), (6.0, 9.0), (9.0, 12.0)]


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "timeline_short.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


def _asset(project_id: uuid.UUID, kind: str, key: str, sha: str) -> Asset:
    return Asset(
        id=uuid.uuid4(),
        project_id=project_id,
        kind=kind,
        storage_key=key,
        mime="video/mp4" if kind == "video" else "audio/wav",
        size_bytes=1,
        sha256=sha,
        duration_s=5.0,
        retention="until_published",
        created_at=NOW,
        updated_at=NOW,
    )


async def _setup(factory: async_sessionmaker[AsyncSession]) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="SCRIPT_REVIEW",
            target_duration_s=480.0,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.flush()
        long_script = Script(
            project_id=project.id,
            production_id=production.id,
            version=1,
            kind="long",
            content={},
            created_at=NOW,
            updated_at=NOW,
        )
        short_script = Script(
            project_id=project.id,
            production_id=production.id,
            version=1,
            kind="short",
            content={},
            created_at=NOW,
            updated_at=NOW,
        )
        session.add_all([long_script, short_script])
        await session.flush()
        scene_ids: list[uuid.UUID] = []
        for position in range(len(SHORT_BOUNDARIES)):
            clip = _asset(project.id, "video", f"clips/{position}", f"{position}" * 64)
            session.add(clip)
            await session.flush()
            scene_id = uuid.uuid4()
            scene_ids.append(scene_id)
            session.add(
                Scene(
                    id=scene_id,
                    project_id=project.id,
                    script_id=short_script.id,
                    position=position,
                    section="body",
                    narration_text="Uma narração curta para o Short.",
                    target_duration_s=3.0,
                    resolved_asset_id=clip.id,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        voiceover = Voiceover(
            id=uuid.uuid4(),
            project_id=project.id,
            production_id=production.id,
            script_id=short_script.id,
            provider="fake",
            scene_audio=[],
            word_timings=[],
            created_at=NOW,
            updated_at=NOW,
        )
        audio = _asset(project.id, "audio", "audio/short.wav", "f" * 64)
        session.add_all([voiceover, audio])
        await session.flush()
        session.add(
            AudioMaster(
                project_id=project.id,
                production_id=production.id,
                variant="short_9x16",
                voiceover_id=voiceover.id,
                asset_id=audio.id,
                duration_s=12.0,
                scene_boundaries=[
                    {"scene_id": str(scene_id), "start_s": start, "end_s": end}
                    for scene_id, (start, end) in zip(scene_ids, SHORT_BOUNDARIES, strict=True)
                ],
                created_at=NOW,
                updated_at=NOW,
            )
        )
        production.current_script_id = long_script.id
        await session.commit()
        return project.id, production.id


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


async def test_short_timeline_is_nine_by_sixteen_with_its_own_audio_master(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)

    result = await timeline_job.build_timeline(
        _ctx(factory, project_id, tmp_path),
        {"production_id": str(production_id), "variant": "short_9x16"},
    )

    assert result["scenes"] == 4
    assert result["total_frames"] == 360
    async with factory() as session:
        render = await session.scalar(select(Render).where(Render.variant == "short_9x16"))
    assert render is not None
    assert render.timeline["profile"]["width"] == 720
    assert render.timeline["profile"]["height"] == 1280
    assert render.timeline["variant"] == "short_9x16"
    assert render.timeline["total_frames"] == 360


async def test_short_timeline_refused_without_a_short_script(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    async with factory() as session:
        short = (await session.execute(select(Script).where(Script.kind == "short"))).scalar_one()
        await session.delete(short)
        await session.commit()

    with pytest.raises(PermanentError) as error:
        await timeline_job.build_timeline(
            _ctx(factory, project_id, tmp_path),
            {"production_id": str(production_id), "variant": "short_9x16"},
        )
    assert error.value.code == "script.short_missing"

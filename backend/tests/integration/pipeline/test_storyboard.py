import asyncio
import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from structlog.testing import capture_logs

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.domain.errors import DomainError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import productions as production_service
from autochannel.pipeline import storyboard

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
SCENE_COUNT = 3


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "storyboard.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _setup(
    factory: async_sessionmaker[AsyncSession], *, with_all_clips: bool = True
) -> tuple[uuid.UUID, uuid.UUID]:
    """Produção em PRODUCING com narração pronta e um clipe por cena."""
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
        for position in range(SCENE_COUNT):
            clip_id = uuid.uuid4()
            session.add(
                Asset(
                    id=clip_id,
                    project_id=project.id,
                    kind="video",
                    storage_key=f"clips/{position}.mp4",
                    mime="video/mp4",
                    size_bytes=1,
                    sha256=f"{position}" * 64,
                    duration_s=4.0,
                    retention="until_published",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            await session.flush()
            session.add(
                Scene(
                    id=uuid.uuid4(),
                    project_id=project.id,
                    script_id=script_id,
                    position=position,
                    section="body",
                    narration_text="Uma narração suficientemente longa.",
                    visual_query_en="calm room",
                    target_duration_s=2.0,
                    resolved_asset_id=clip_id if with_all_clips or position < 2 else None,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        session.add(
            Voiceover(
                project_id=project.id,
                production_id=production_id,
                script_id=script_id,
                provider="fake",
                scene_audio=[],
                word_timings=[{"w": "Uma", "start": 0.0, "end": 0.5, "scene": "x"}],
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
        "storyboard.build",
        "test",
        factory,
        project_id=project_id,
        storage_root=root / "storage",
    )


def _patch_extract(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    calls: list[float] = []

    async def fake_extract(clip: Path, out: Path, *, at_s: float) -> None:
        calls.append(at_s)
        await asyncio.to_thread(
            out.write_bytes, b"\xff\xd8\xff\xd9"
        )  # JPEG mínimo; o ffmpeg real não roda nos testes

    monkeypatch.setattr(storyboard, "extract_poster", fake_extract)
    return calls


def _patch_gate(monkeypatch: pytest.MonkeyPatch, value: bool) -> None:
    async def fake_gate(_session: AsyncSession, _project_id: uuid.UUID) -> bool:
        return value

    monkeypatch.setattr(storyboard, "storyboard_gate", fake_gate)


async def test_not_ready_while_a_scene_has_no_clip(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory, with_all_clips=False)
    calls = _patch_extract(monkeypatch)
    _patch_gate(monkeypatch, False)

    result = await storyboard.build_storyboard(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result == {"ready": False, "posters": 0}
    assert calls == []


async def test_ready_builds_one_poster_per_scene_and_starts_audio_master(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    calls = _patch_extract(monkeypatch)
    _patch_gate(monkeypatch, False)

    result = await storyboard.build_storyboard(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["posters"] == SCENE_COUNT
    assert result["applied"] is True
    assert calls == [2.0, 2.0, 2.0]  # frame do meio de um clipe de 4 s
    async with factory() as session:
        scenes_with_poster = await session.scalar(
            select(func.count()).select_from(Scene).where(Scene.poster_asset_id.is_not(None))
        )
        production = await session.get(Production, production_id)
        audio_jobs = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "audio.master")
        )
    assert scenes_with_poster == SCENE_COUNT
    assert production is not None
    assert production.status == "PRODUCING"  # sem portão, segue direto para o áudio mestre
    assert audio_jobs == 1


async def test_gate_stops_the_production_in_storyboard_review(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_extract(monkeypatch)
    _patch_gate(monkeypatch, True)

    result = await storyboard.build_storyboard(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["applied"] is True
    async with factory() as session:
        production = await session.get(Production, production_id)
        audio_jobs = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "audio.master")
        )
    assert production is not None
    assert production.status == "STORYBOARD_REVIEW"
    assert audio_jobs == 0


async def test_rerun_builds_no_new_posters(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    calls = _patch_extract(monkeypatch)
    _patch_gate(monkeypatch, False)
    ctx = _ctx(factory, project_id, tmp_path)
    await storyboard.build_storyboard(ctx, {"production_id": str(production_id)})

    result = await storyboard.build_storyboard(ctx, {"production_id": str(production_id)})

    assert result["posters"] == 0
    assert len(calls) == SCENE_COUNT


async def _set_status(
    factory: async_sessionmaker[AsyncSession], production_id: uuid.UUID, status: str
) -> None:
    async with factory() as session:
        production = await session.get(Production, production_id)
        assert production is not None
        production.status = status
        await session.commit()


@pytest.mark.parametrize("status", ["FAILED", "ARCHIVED"])
async def test_sibling_job_failed_or_archived_concludes_and_logs(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: str
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_extract(monkeypatch)
    _patch_gate(monkeypatch, False)
    await _set_status(factory, production_id, status)
    ctx = _ctx(factory, project_id, tmp_path)

    with capture_logs() as logs:
        result = await storyboard.build_storyboard(ctx, {"production_id": str(production_id)})

    assert result["posters"] == 0
    assert result.get("applied") is not True
    skipped = [entry for entry in logs if entry["event"] == "storyboard_ready_skipped"]
    assert len(skipped) == 1
    assert skipped[0]["production_id"] == str(production_id)
    assert skipped[0]["project_id"] == str(project_id)
    assert skipped[0]["job_id"] == str(ctx.job_id)
    async with factory() as session:
        production = await session.get(Production, production_id)
        audio_jobs = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "audio.master")
        )
    assert production is not None
    assert production.status == status
    assert audio_jobs == 0


async def test_production_fails_after_posters_built_skips_event_and_logs(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """O outro job falha enquanto os pôsteres são gerados: o evento não é aplicado."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_gate(monkeypatch, False)

    async def extract_then_fail(clip: Path, out: Path, *, at_s: float) -> None:
        await asyncio.to_thread(out.write_bytes, b"\xff\xd8\xff\xd9")
        await _set_status(factory, production_id, "FAILED")

    monkeypatch.setattr(storyboard, "extract_poster", extract_then_fail)

    with capture_logs() as logs:
        result = await storyboard.build_storyboard(
            _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
        )

    assert result["applied"] is False
    assert [e["reason"] for e in logs if e["event"] == "storyboard_ready_skipped"] == [
        "production_not_active"
    ]


async def test_real_state_machine_error_is_not_swallowed(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id = await _setup(factory)
    _patch_extract(monkeypatch)
    _patch_gate(monkeypatch, False)

    async def conflict(*_args: object, **_kwargs: object) -> None:
        raise DomainError(code="production.conflict", title="conflito", status=409)

    monkeypatch.setattr(production_service, "apply_event", conflict)

    with pytest.raises(DomainError):
        await storyboard.build_storyboard(
            _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
        )

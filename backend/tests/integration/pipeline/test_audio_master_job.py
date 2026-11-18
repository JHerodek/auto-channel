import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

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
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import audio_master as audio_job
from autochannel.render import audio_master as render_audio
from autochannel.render.ffmpeg.run import run_checked
from autochannel.settings.resolver import ResolvedSettings
from autochannel.settings.service import SettingsService

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
TONES = [1.0, 1.5, 0.5]  # segundos; total 3.0 s -> 90 quadros a 30 fps


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "audio.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _tone(path: Path, seconds: float, frequency: int = 440) -> None:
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
            f"sine=frequency={frequency}:duration={seconds}",
            "-ac",
            "1",
            str(path),
        ],
        timeout_s=60,
    )


async def _setup(
    factory: async_sessionmaker[AsyncSession], root: Path
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Produção com narração de 3 cenas (áudios reais no storage) e, opcionalmente, trilha."""
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PRODUCING",
                target_duration_s=3.0,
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
        scene_audio: list[dict[str, Any]] = []
        for position, seconds in enumerate(TONES):
            key = f"audio/scene-{position}.wav"
            await _tone(root / "storage" / key, seconds, frequency=300 + position * 50)
            asset = Asset(
                id=uuid.uuid4(),
                project_id=project.id,
                kind="audio",
                storage_key=key,
                mime="audio/wav",
                size_bytes=1,
                sha256=f"{position}" * 64,
                duration_s=seconds,
                retention="until_published",
                created_at=NOW,
                updated_at=NOW,
            )
            session.add(asset)
            await session.flush()
            scene_id = uuid.uuid4()
            session.add(
                Scene(
                    id=scene_id,
                    project_id=project.id,
                    script_id=script_id,
                    position=position,
                    section="body",
                    narration_text="Uma narração suficientemente longa.",
                    target_duration_s=seconds,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            scene_audio.append(
                {"scene_id": str(scene_id), "asset_id": str(asset.id), "duration_s": seconds}
            )
        session.add(
            Voiceover(
                project_id=project.id,
                production_id=production_id,
                script_id=script_id,
                provider="fake",
                scene_audio=scene_audio,
                word_timings=[],
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await _tone(root / "storage" / "music/track.wav", 0.8, frequency=220)
        music = Asset(
            id=uuid.uuid4(),
            project_id=project.id,
            kind="music",
            storage_key="music/track.wav",
            mime="audio/wav",
            size_bytes=1,
            sha256="m" * 64,
            duration_s=0.8,
            retention="permanent",
            source={"license": "CC0", "attribution_required": False},
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(music)
        production = await session.get(Production, production_id)
        assert production is not None
        production.current_script_id = script_id
        await session.commit()
        return project.id, production_id, music.id


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        "audio.master",
        "test",
        factory,
        project_id=project_id,
        allow_fake=True,
        storage_root=root / "storage",
    )


def _patch_music(monkeypatch: pytest.MonkeyPatch, music_asset_id: str) -> None:
    """Liga a trilha nas configurações de vídeo do projeto (o registro real lê do banco)."""
    original = SettingsService.resolve_for

    async def with_music(
        self: SettingsService, namespace: str, project_id: uuid.UUID | None = None, **kwargs: Any
    ) -> ResolvedSettings:
        resolved = await original(self, namespace, project_id, **kwargs)
        if namespace == "video":
            return ResolvedSettings(values={**resolved.values, "music_asset_id": music_asset_id})
        return resolved

    monkeypatch.setattr(SettingsService, "resolve_for", with_music)


def _count_mixes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    original = render_audio.mix_master

    async def counting(*args: Any, **kwargs: Any) -> None:
        calls.append(1)
        await original(*args, **kwargs)

    monkeypatch.setattr(render_audio, "mix_master", counting)
    return calls


async def test_master_has_measured_boundaries_and_a_frame_grid(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    calls = _count_mixes(monkeypatch)

    result = await audio_job.build_audio_master(
        _ctx(factory, project_id, tmp_path), {"production_id": str(production_id)}
    )

    assert result["cached"] is False
    assert result["scenes"] == 3
    assert len(calls) == 1
    async with factory() as session:
        master = await session.scalar(select(AudioMaster))
        timelines = await session.scalar(
            select(func.count()).select_from(Job).where(Job.type == "timeline.build")
        )
    assert master is not None
    assert master.asset_id is not None
    counts = [entry["frame_count"] for entry in master.scene_boundaries]
    assert sum(counts) == round(3.0 * 30) == 90
    starts = [entry["start_frame"] for entry in master.scene_boundaries]
    assert starts == [0, 30, 75]
    assert timelines == 1


async def test_rerun_with_the_same_inputs_comes_from_cache(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    calls = _count_mixes(monkeypatch)
    ctx = _ctx(factory, project_id, tmp_path)
    await audio_job.build_audio_master(ctx, {"production_id": str(production_id)})
    mixes_after_first = len(calls)

    result = await audio_job.build_audio_master(ctx, {"production_id": str(production_id)})

    assert result["cached"] is True
    assert len(calls) == mixes_after_first  # nada de FFmpeg de novo


async def test_adding_a_music_track_changes_the_mix_and_the_hash(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, music_id = await _setup(factory, tmp_path)
    calls = _count_mixes(monkeypatch)
    ctx = _ctx(factory, project_id, tmp_path)
    await audio_job.build_audio_master(ctx, {"production_id": str(production_id)})
    async with factory() as session:
        without_music = await session.scalar(select(AudioMaster))
    assert without_music is not None
    hash_without = without_music.content_hash

    _patch_music(monkeypatch, str(music_id))
    result = await audio_job.build_audio_master(ctx, {"production_id": str(production_id)})

    assert result["cached"] is False
    assert len(calls) == 2
    async with factory() as session:
        with_music = await session.scalar(select(AudioMaster))
    assert with_music is not None
    assert with_music.music_asset_id == music_id
    assert with_music.content_hash != hash_without


async def test_same_audio_under_new_scene_ids_is_not_served_from_cache(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, _ = await _setup(factory, tmp_path)
    calls = _count_mixes(monkeypatch)
    ctx = _ctx(factory, project_id, tmp_path)
    await audio_job.build_audio_master(ctx, {"production_id": str(production_id)})
    async with factory() as session:
        voiceover = await session.scalar(select(Voiceover))
        assert voiceover is not None
        voiceover.scene_audio = [
            {**entry, "scene_id": str(uuid.uuid4())} for entry in voiceover.scene_audio
        ]
        await session.commit()

    result = await audio_job.build_audio_master(ctx, {"production_id": str(production_id)})

    assert result["cached"] is False  # as fronteiras guardadas apontariam para cenas antigas
    assert len(calls) == 2

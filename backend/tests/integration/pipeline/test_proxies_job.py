"""Job `proxy.build` (F3-T14, passo 4): proxy, sprite e forma de onda com FFmpeg real."""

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
from autochannel.db.models.production import Production
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import proxies
from autochannel.render.ffmpeg.run import run_checked
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "proxies.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _make_clip(path: Path) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=640x360:rate=30:duration=4",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout_s=120,
    )


async def _make_tone(path: Path) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=2",
            str(path),
        ],
        timeout_s=120,
    )


async def _setup(
    factory: async_sessionmaker[AsyncSession], tmp_path: Path
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Projeto, produção e dois assets (clipe de vídeo e áudio) gravados no storage do teste."""
    storage = LocalStorage(tmp_path / "storage")
    clip_file = tmp_path / "clip.mp4"
    tone_file = tmp_path / "tone.wav"
    await _make_clip(clip_file)
    await _make_tone(tone_file)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            id=uuid.uuid4(),
            project_id=project.id,
            working_title="Sono",
            status="PRODUCING",
            target_duration_s=6.0,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.flush()
        clip = await ingest(session, storage, project.id, clip_file, "video")
        tone = await ingest(session, storage, project.id, tone_file, "audio")
        await session.commit()
        return project.id, clip.id, tone.id


def _ctx(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, root: Path
) -> JobContext:
    return JobContext(
        uuid.uuid4(),
        "proxy.build",
        "test",
        factory,
        project_id=project_id,
        storage_root=root,
    )


async def _production_id(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> str:
    async with factory() as session:
        return str(
            await session.scalar(select(Production.id).where(Production.project_id == project_id))
        )


async def _count_assets(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> int:
    async with factory() as session:
        return int(
            await session.scalar(
                select(func.count()).select_from(Asset).where(Asset.project_id == project_id)
            )
            or 0
        )


async def test_clip_gets_proxy_and_sprite_with_one_thumbnail_per_second(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, clip_id, _ = await _setup(factory, tmp_path)
    production_id = await _production_id(factory, project_id)
    root = tmp_path / "storage"

    result = await proxies.build_proxies(
        _ctx(factory, project_id, root),
        {"production_id": production_id, "asset_id": str(clip_id)},
    )

    async with factory() as session:
        proxy = await session.get(Asset, uuid.UUID(result["proxy_asset_id"]))
        sprite = await session.get(Asset, uuid.UUID(result["sprite_asset_id"]))
    assert proxy is not None
    assert proxy.kind == "video"
    assert proxy.source["proxy_of"] == str(clip_id)
    assert proxy.retention == "ephemeral"
    assert sprite is not None
    assert sprite.kind == "thumbnail"
    assert sprite.source["manifest"]["count"] == 4  # clipe de 4 s: uma miniatura por segundo
    assert sprite.source["manifest"]["interval_s"] == 1
    assert sprite.source["manifest"]["w"] == sprite.width  # tira: largura = soma das miniaturas


async def test_repeating_the_job_does_not_create_new_assets(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, clip_id, _ = await _setup(factory, tmp_path)
    production_id = await _production_id(factory, project_id)
    ctx_payload = {"production_id": production_id, "asset_id": str(clip_id)}
    first = await proxies.build_proxies(
        _ctx(factory, project_id, tmp_path / "storage"), ctx_payload
    )
    before = await _count_assets(factory, project_id)

    second = await proxies.build_proxies(
        _ctx(factory, project_id, tmp_path / "storage"), ctx_payload
    )

    assert second == first
    assert await _count_assets(factory, project_id) == before


async def test_master_audio_gets_a_waveform_asset_once(engine: AsyncEngine, tmp_path: Path) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, _, tone_id = await _setup(factory, tmp_path)
    production_id = await _production_id(factory, project_id)
    payload = {"production_id": production_id, "audio_asset_id": str(tone_id)}

    first = await proxies.build_proxies(_ctx(factory, project_id, tmp_path / "storage"), payload)
    second = await proxies.build_proxies(_ctx(factory, project_id, tmp_path / "storage"), payload)

    assert second == first
    async with factory() as session:
        wave = await session.get(Asset, uuid.UUID(first["waveform_asset_id"]))
    assert wave is not None
    assert wave.kind == "waveform"
    assert wave.source["waveform_of"] == str(tone_id)

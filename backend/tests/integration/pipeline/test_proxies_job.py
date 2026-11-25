"""Job `proxy.build` (F3-T14, passo 4): proxy, sprite e forma de onda com FFmpeg real."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PIL import Image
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
from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.render.proxies import SPRITE_MAX_WIDTH, WaveformBuilder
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


async def _make_clip(path: Path, *, rate: int = 30, pix_fmt: str = "yuv420p") -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=size=640x360:rate={rate}:duration=4",
            "-c:v",
            "libx264",
            "-pix_fmt",
            pix_fmt,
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
    factory: async_sessionmaker[AsyncSession],
    tmp_path: Path,
    *,
    rate: int = 30,
    pix_fmt: str = "yuv420p",
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Projeto, produção e dois assets (clipe de vídeo e áudio) gravados no storage do teste."""
    storage = LocalStorage(tmp_path / "storage")
    clip_file = tmp_path / "clip.mp4"
    tone_file = tmp_path / "tone.wav"
    await _make_clip(clip_file, rate=rate, pix_fmt=pix_fmt)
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


async def test_10_bit_444_source_gets_an_8_bit_420_proxy_at_the_profile_fps(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    """Fonte H.264 High 4:4:4 10 bits a 25 fps: o proxy sai yuv420p, perfil High e 30 fps."""
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, clip_id, _ = await _setup(factory, tmp_path, rate=25, pix_fmt="yuv444p10le")
    production_id = await _production_id(factory, project_id)
    root = tmp_path / "storage"

    result = await proxies.build_proxies(
        _ctx(factory, project_id, root),
        {"production_id": production_id, "asset_id": str(clip_id)},
    )

    async with factory() as session:
        proxy = await session.get(Asset, uuid.UUID(result["proxy_asset_id"]))
    assert proxy is not None
    stream = (await ffprobe_json(LocalStorage(root).local_path(proxy.storage_key)))["streams"][0]
    assert stream["pix_fmt"] == "yuv420p"
    assert stream["profile"] == "High"
    assert stream["r_frame_rate"] == "30/1"


async def test_waveform_reads_the_pcm_in_blocks(
    engine: AsyncEngine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    _, _, _ = await _setup(factory, tmp_path)
    fed: list[int] = []
    original = WaveformBuilder.feed

    def spy(self: WaveformBuilder, chunk: bytes) -> None:
        fed.append(len(chunk))
        original(self, chunk)

    monkeypatch.setattr(WaveformBuilder, "feed", spy)
    monkeypatch.setattr(proxies, "PCM_CHUNK", 4096)

    wave = await proxies.waveform_for(tmp_path / "tone.wav")

    assert len(fed) > 1  # vários blocos, nunca o PCM inteiro de uma vez
    assert max(fed) <= 4096
    peaks = wave["peaks"]
    assert isinstance(peaks, list)
    assert len(peaks) == 40  # 2 s em janelas de 50 ms
    assert len(set(peaks[1:-1])) == 1  # tom constante


def test_long_clip_sprite_is_a_bounded_strip(tmp_path: Path) -> None:
    """Clipe longo: a tira usa uma miniatura a cada N segundos e cabe no limite do JPEG."""
    thumbs = []
    for index in range(1, 1201):
        path = tmp_path / f"thumb_{index:06d}.jpg"
        Image.new("RGB", (100, 56), (index % 256, 0, 0)).save(path, "JPEG")
        thumbs.append(path)

    width, height, step, count = proxies._stitch(thumbs, tmp_path / "sprite.jpg")

    assert width <= SPRITE_MAX_WIDTH
    assert (height, step, count) == (56, 2, 600)
    assert width == count * 100

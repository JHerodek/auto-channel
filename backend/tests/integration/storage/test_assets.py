from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.repositories import projects
from autochannel.storage.assets import ingest
from autochannel.storage.local import LocalStorage


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "assets.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def test_same_content_twice_yields_one_row_and_one_file(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    storage = LocalStorage(tmp_path / "storage")
    first = tmp_path / "a.mp4"
    first.write_bytes(b"conteudo igual")
    second = tmp_path / "copia-temporaria.mp4"
    second.write_bytes(b"conteudo igual")
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        one = await ingest(session, storage, project.id, first, "video")
        two = await ingest(session, storage, project.id, second, "video", delete_source=True)
        await session.commit()
        project_id = project.id
    assert one.id == two.id
    assert not second.exists()  # a origem temporária foi apagada
    async with factory() as session:
        rows = await session.scalar(select(func.count()).select_from(Asset))
    assert rows == 1
    files = [p for p in (tmp_path / "storage").rglob("*") if p.is_file()]
    assert len(files) == 1
    assert one.storage_key.startswith(f"projects/{project_id}/video/")


async def test_same_name_different_content_gives_two_assets(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    storage = LocalStorage(tmp_path / "storage")
    first = tmp_path / "um" / "clip.mp4"
    second = tmp_path / "dois" / "clip.mp4"
    for path, content in ((first, b"um"), (second, b"dois")):
        path.parent.mkdir()
        path.write_bytes(content)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        await ingest(session, storage, project.id, first, "video")
        await ingest(session, storage, project.id, second, "video")
        await session.commit()
    async with factory() as session:
        count = await session.scalar(select(func.count()).select_from(Asset))
    assert count == 2


async def test_media_metadata_comes_from_ffprobe(engine: AsyncEngine, tmp_path: Path) -> None:
    from autochannel.render.ffmpeg.run import run_checked

    factory = async_sessionmaker(engine, expire_on_commit=False)
    storage = LocalStorage(tmp_path / "storage")
    clip = tmp_path / "clip.mp4"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=320x240:rate=30:duration=1",
            "-y",
            str(clip),
        ],
        timeout_s=60,
    )
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        asset = await ingest(session, storage, project.id, clip, "video")
        await session.commit()
    assert asset.width == 320
    assert asset.height == 240
    assert asset.duration_s == pytest.approx(1.0, abs=0.1)


async def test_non_media_file_is_ingested_without_metadata(
    engine: AsyncEngine, tmp_path: Path
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    storage = LocalStorage(tmp_path / "storage")
    text = tmp_path / "nota.mp4"
    text.write_bytes(b"isto nao e midia")
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        asset = await ingest(session, storage, project.id, text, "video")
        await session.commit()
    assert asset.width is None
    assert asset.duration_s is None

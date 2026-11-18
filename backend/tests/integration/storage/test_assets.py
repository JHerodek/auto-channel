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

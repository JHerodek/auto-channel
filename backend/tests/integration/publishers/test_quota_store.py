"""Cota persistida em `usage_records` (F1-T24b): seis uploads passam, o sétimo é negado."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from autochannel.db.base import Base
from autochannel.db.repositories import projects
from autochannel.publishers.quota import YOUTUBE, reserve, used_today

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'quota.db'}")
    async with db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _project_id(factory: async_sessionmaker[AsyncSession]) -> uuid.UUID:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        await session.commit()
        return project.id


async def test_sixth_upload_fits_and_the_seventh_is_refused(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project_id(factory)

    allowed = []
    for _ in range(7):
        async with factory() as session:
            decision = await reserve(
                session, YOUTUBE, "videos.insert", now=NOW, project_id=project_id, job_id=None
            )
            await session.commit()
            allowed.append(decision.allowed)

    assert allowed == [True] * 6 + [False]
    async with factory() as session:
        assert await used_today(session, YOUTUBE, NOW) == 9600


async def test_other_day_starts_from_zero(engine: AsyncEngine) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project_id(factory)
    async with factory() as session:
        for _ in range(6):
            await reserve(
                session, YOUTUBE, "videos.insert", now=NOW, project_id=project_id, job_id=None
            )
        await session.commit()

    tomorrow = datetime(2026, 11, 19, 12, 0, tzinfo=UTC)
    async with factory() as session:
        assert await used_today(session, YOUTUBE, tomorrow) == 0

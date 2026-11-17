from datetime import UTC, datetime

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.jobs.queue import enqueue

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_enqueue_then_rollback_leaves_no_job(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await enqueue(session, "test.echo", {"a": 1}, now=NOW)
        await session.rollback()

    async with factory() as session:
        count = await session.scalar(select(func.count()).select_from(Job))

    assert count == 0


async def test_same_idempotency_key_returns_the_same_job(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        first = await enqueue(session, "test.echo", {}, now=NOW, idempotency_key="k-1")
        await session.flush()
        second = await enqueue(session, "test.echo", {}, now=NOW, idempotency_key="k-1")
        await session.commit()

    async with factory() as session:
        count = await session.scalar(select(func.count()).select_from(Job))

    assert first.id == second.id
    assert count == 1

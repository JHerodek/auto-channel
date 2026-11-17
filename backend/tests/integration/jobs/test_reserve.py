import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.jobs.queue import enqueue, reserve
from autochannel.jobs.types import Capability

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
IO = {Capability.IO}


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _enqueue_many(factory: async_sessionmaker[AsyncSession], count: int) -> list[uuid.UUID]:
    ids: list[uuid.UUID] = []
    async with factory() as session:
        for index in range(count):
            job = await enqueue(session, "test.echo", {"i": index}, now=NOW)
            ids.append(job.id)
        await session.commit()
    return ids


async def test_each_job_is_reserved_exactly_once(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    created = await _enqueue_many(factory, 50)

    async def worker(name: str) -> list[uuid.UUID]:
        reserved: list[uuid.UUID] = []
        while True:
            async with factory() as session:
                job = await reserve(session, name, IO, now=NOW)
                await session.commit()
            if job is None:
                return reserved
            reserved.append(job.id)

    results = await asyncio.gather(*(worker(f"w{i}") for i in range(10)))
    all_reserved = [job_id for batch in results for job_id in batch]

    assert len(all_reserved) == 50
    assert sorted(all_reserved) == sorted(created)


async def test_job_with_future_run_after_is_not_reserved(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await enqueue(session, "later", {}, now=NOW, run_after=NOW + timedelta(hours=1))
        await session.commit()

    async with factory() as session:
        job = await reserve(session, "w", IO, now=NOW)

    assert job is None


async def test_lower_priority_number_goes_first(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await enqueue(session, "normal", {}, now=NOW, priority=100)
        urgent = await enqueue(session, "urgent", {}, now=NOW, priority=0)
        await session.commit()

    async with factory() as session:
        first = await reserve(session, "w", IO, now=NOW)
        await session.commit()

    assert first is not None
    assert first.id == urgent.id


async def test_capability_filter_skips_jobs_for_other_capabilities(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await enqueue(session, "gpu.job", {}, now=NOW, required_capability=Capability.GPU)
        await session.commit()

    async with factory() as session:
        job = await reserve(session, "w", IO, now=NOW)

    assert job is None

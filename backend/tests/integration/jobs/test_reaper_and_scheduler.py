from datetime import timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base, utcnow
from autochannel.db.models.job import Job
from autochannel.jobs.queue import enqueue, reserve
from autochannel.jobs.types import Capability
from autochannel.scheduler.runner import build_scheduler, run_reaper


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_reaper_requeues_a_job_whose_lease_expired(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    long_ago = utcnow() - timedelta(hours=1)
    async with factory() as session:
        job = await enqueue(session, "test.echo", {}, now=long_ago)
        await session.commit()
        job_id = job.id
    async with factory() as session:
        await reserve(session, "w1", {Capability.IO}, now=long_ago, lease_seconds=60)
        await session.commit()

    reaped = await run_reaper(factory)

    async with factory() as session:
        row = await session.get(Job, job_id)
    assert reaped == 1
    assert row is not None
    assert row.status == "queued"


async def test_scheduler_registers_reaper_and_purge(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    scheduler = build_scheduler(factory)
    ids = {job.id for job in scheduler.get_jobs()}

    assert {"reaper", "purge_job_events"} <= ids

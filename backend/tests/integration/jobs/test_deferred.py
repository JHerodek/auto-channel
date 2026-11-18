"""Job adiado (F1-T24b): volta à fila no horário pedido e não gasta tentativa."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.db.models.job_event import JobEvent
from autochannel.jobs.errors import DeferredError
from autochannel.jobs.queue import enqueue, fail_job, reserve
from autochannel.jobs.types import Capability, JobStatus

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
IO = {Capability.IO}


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_deferred_job_returns_to_queue_without_spending_an_attempt(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    resume_at = NOW + timedelta(hours=8)
    async with factory() as session:
        job = await enqueue(session, "test.echo", {}, now=NOW, max_attempts=3)
        await session.commit()
        job_id = job.id
    async with factory() as session:
        reserved = await reserve(session, "w1", IO, now=NOW)
        assert reserved is not None
        assert reserved.attempts == 1
        await session.commit()

    async with factory() as session:
        result = await fail_job(
            session,
            job_id,
            "w1",
            DeferredError("quota.exhausted", resume_at, "cota esgotada"),
            now=NOW,
        )
        await session.commit()

    assert result.status == JobStatus.QUEUED.value
    assert result.attempts == 0
    assert result.run_after == resume_at
    async with factory() as session:
        events = (
            (await session.execute(select(JobEvent.message).where(JobEvent.job_id == job_id)))
            .scalars()
            .all()
        )
    assert "deferred" in events
    assert "retry_scheduled" not in events
    assert (await _count_jobs(factory)) == 1


async def _count_jobs(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        return len((await session.execute(select(Job))).scalars().all())

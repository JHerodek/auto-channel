import random
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.db.models.job_event import JobEvent
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.jobs.events import purge_old_events, record_event
from autochannel.jobs.queue import complete, enqueue, fail_job, reserve
from autochannel.jobs.types import Capability, JobStatus

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
IO = {Capability.IO}


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_enqueue_reserve_complete_leaves_three_events_in_order(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        job = await enqueue(session, "test.echo", {}, now=NOW)
        await session.commit()
        job_id = job.id
    async with factory() as session:
        await reserve(session, "w1", IO, now=NOW)
        await session.commit()
    async with factory() as session:
        await complete(session, job_id, "w1", None, now=NOW)
        await session.commit()

    async with factory() as session:
        events = (
            (
                await session.execute(
                    select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.id)
                )
            )
            .scalars()
            .all()
        )

    assert [e.message for e in events] == ["enqueued", "reserved", "succeeded"]


async def test_purge_removes_only_events_older_than_thirty_days(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        job = await enqueue(session, "test.echo", {}, now=NOW)
        await record_event(session, job.id, "info", "velho", now=NOW - timedelta(days=31))
        await record_event(session, job.id, "info", "recente", now=NOW - timedelta(days=29))
        await session.commit()

    async with factory() as session:
        removed = await purge_old_events(session, now=NOW)
        await session.commit()

    async with factory() as session:
        messages = (await session.execute(select(JobEvent.message))).scalars().all()
    assert removed == 1
    assert "velho" not in messages
    assert "recente" in messages


@pytest.mark.parametrize(
    ("exc", "attempts", "expected_status"),
    [
        (PermanentError("budget.exceeded"), 1, JobStatus.FAILED.value),
        (RetryableError("provider.down"), 1, JobStatus.QUEUED.value),
        (RetryableError("provider.down"), 3, JobStatus.DEAD.value),
    ],
)
async def test_fail_job_transitions(
    factory: async_sessionmaker[AsyncSession],
    exc: Exception,
    attempts: int,
    expected_status: str,
) -> None:
    async with factory() as session:
        job = await enqueue(session, "test.echo", {}, now=NOW, max_attempts=3)
        await session.commit()
        job_id = job.id
    async with factory() as session:
        for _ in range(attempts):
            reserved = await reserve(session, "w1", IO, now=NOW)
            assert reserved is not None
            await session.commit()
            if _ < attempts - 1:
                # Simula o retorno à fila entre tentativas (libera o lease e zera run_after).
                await session.execute(
                    update(Job)
                    .where(Job.id == job_id)
                    .values(status="queued", lease_owner=None, lease_expires_at=None, run_after=NOW)
                )
                await session.commit()

    async with factory() as session:
        result = await fail_job(session, job_id, "w1", exc, now=NOW, rng=random.Random(3))  # noqa: S311
        await session.commit()

    assert result.status == expected_status
    if expected_status == JobStatus.QUEUED.value:
        assert result.run_after > NOW

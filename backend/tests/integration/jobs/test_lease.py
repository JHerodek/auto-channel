import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import complete, enqueue, extend_lease, reserve, update_progress
from autochannel.jobs.reaper import reap_expired
from autochannel.jobs.types import Capability, JobStatus

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
IO = {Capability.IO}


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _leased_job(factory: async_sessionmaker[AsyncSession], worker: str) -> uuid.UUID:
    async with factory() as session:
        await enqueue(session, "test.echo", {}, now=NOW)
        await session.commit()
    async with factory() as session:
        job = await reserve(session, worker, IO, now=NOW)
        await session.commit()
    assert job is not None
    return job.id


async def test_complete_by_the_lease_owner(factory: async_sessionmaker[AsyncSession]) -> None:
    job_id = await _leased_job(factory, "w1")

    async with factory() as session:
        job = await complete(session, job_id, "w1", {"ok": True}, now=NOW)
        await session.commit()

    assert job.status == JobStatus.SUCCEEDED.value
    assert job.result == {"ok": True}


async def test_other_worker_gets_lease_lost(factory: async_sessionmaker[AsyncSession]) -> None:
    job_id = await _leased_job(factory, "w1")

    async with factory() as session:
        with pytest.raises(DomainError) as info:
            await complete(session, job_id, "intruso", None, now=NOW)

    assert info.value.code == "jobs.lease_lost"
    assert info.value.status == 409


async def test_extend_lease_and_progress_require_ownership(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    job_id = await _leased_job(factory, "w1")

    async with factory() as session:
        extended = await extend_lease(session, job_id, "w1", now=NOW + timedelta(seconds=10))
        progress = await update_progress(session, job_id, "w1", 0.5, "metade")
        await session.commit()
        assert extended.lease_expires_at is not None
        assert progress.progress == 0.5

    async with factory() as session:
        with pytest.raises(DomainError) as info:
            await update_progress(session, job_id, "outro", 0.9)
    assert info.value.code == "jobs.lease_lost"


async def test_reaper_requeues_expired_lease_with_attempts_left(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    job_id = await _leased_job(factory, "w1")  # attempts=1, max_attempts=3

    async with factory() as session:
        reaped = await reap_expired(session, now=NOW + timedelta(minutes=5))
        await session.commit()

    async with factory() as session:
        job = await session.get(Job, job_id)
    assert reaped == 1
    assert job is not None
    assert job.status == JobStatus.QUEUED.value
    assert job.attempts == 1
    assert job.lease_owner is None


async def test_reaper_kills_job_without_attempts_left(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        job = await enqueue(session, "test.echo", {}, now=NOW, max_attempts=1)
        await session.commit()
        job_id = job.id
    async with factory() as session:
        await reserve(session, "w1", IO, now=NOW, lease_seconds=60)
        await session.commit()

    async with factory() as session:
        await reap_expired(session, now=NOW + timedelta(minutes=5))
        await session.commit()

    async with factory() as session:
        dead = await session.get(Job, job_id)
    assert dead is not None
    assert dead.status == JobStatus.DEAD.value
    assert dead.error == {"code": "jobs.lease_expired"}


async def test_valid_lease_is_left_alone(factory: async_sessionmaker[AsyncSession]) -> None:
    job_id = await _leased_job(factory, "w1")

    async with factory() as session:
        reaped = await reap_expired(session, now=NOW + timedelta(seconds=10))
        await session.commit()

    async with factory() as session:
        job = await session.get(Job, job_id)
    assert reaped == 0
    assert job is not None
    assert job.status == JobStatus.LEASED.value

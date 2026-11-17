import asyncio
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

import autochannel.jobs.handlers_dev  # noqa: F401  (registra test.echo e test.sleep)
from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.jobs.queue import enqueue
from autochannel.jobs.worker import Worker

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _statuses(factory: async_sessionmaker[AsyncSession]) -> list[str]:
    async with factory() as session:
        rows = (await session.execute(select(Job.status))).scalars().all()
    return list(rows)


async def _wait_until(predicate: Callable[[], Awaitable[bool]], max_seconds: float = 5.0) -> None:
    for _ in range(int(max_seconds / 0.02)):
        if await predicate():
            return
        await asyncio.sleep(0.02)
    raise AssertionError("condição não ocorreu a tempo")


async def test_worker_runs_three_echo_jobs_to_success(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        for index in range(3):
            await enqueue(session, "test.echo", {"i": index}, now=NOW)
        await session.commit()

    worker = Worker(factory, poll_seconds=0.02)
    task = asyncio.create_task(worker.run())
    try:
        await _wait_until(lambda: _all_in(factory, "succeeded", 3))
    finally:
        await worker.stop(grace_seconds=2)
        await task

    statuses = await _statuses(factory)
    assert sorted(statuses) == ["succeeded"] * 3


async def _all_in(factory: async_sessionmaker[AsyncSession], status: str, count: int) -> bool:
    statuses = await _statuses(factory)
    return len(statuses) == count and all(s == status for s in statuses)


async def test_graceful_stop_returns_running_job_without_spending_attempt(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        job = await enqueue(session, "test.sleep", {"seconds": 10}, now=NOW)
        await session.commit()
        job_id = job.id

    worker = Worker(factory, poll_seconds=0.02, lease_seconds=60)
    task = asyncio.create_task(worker.run())

    async def running() -> bool:
        async with factory() as session:
            row = await session.get(Job, job_id)
            return row is not None and row.status == "leased"

    await _wait_until(running)
    await worker.stop(grace_seconds=0.2)
    await task

    async with factory() as session:
        row = await session.get(Job, job_id)
    assert row is not None
    assert row.status == "queued"
    assert row.attempts == 0
    assert row.lease_owner is None

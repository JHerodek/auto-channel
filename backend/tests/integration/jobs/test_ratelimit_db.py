import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.job import Job
from autochannel.db.models.rate_bucket import RateBucket
from autochannel.jobs.queue import complete, enqueue, reserve
from autochannel.jobs.ratelimit import Limits, RateLimiter
from autochannel.jobs.types import Capability

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
IO = {Capability.IO}
KEY = "gemini:cred-1"


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_two_sessions_see_the_same_bucket_state(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    limiter = RateLimiter()
    async with factory() as session:
        first = await limiter.acquire(session, KEY, Limits(rpm=10), now=NOW)
        await session.commit()
    async with factory() as session:
        row = await session.get(RateBucket, KEY)
        assert row is not None
        assert first.allowed
        assert float(row.tokens_minute) == 9.0


async def test_day_used_survives_reopening_the_engine(tmp_path: Path) -> None:
    url = f"sqlite+aiosqlite:///{tmp_path / 'rl.db'}"
    engine = create_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await RateLimiter().acquire(session, KEY, Limits(rpd=5), now=NOW)
        await session.commit()
    await engine.dispose()

    reopened = create_engine(url)
    try:
        factory2 = async_sessionmaker(reopened, expire_on_commit=False)
        async with factory2() as session:
            row = await session.get(RateBucket, KEY)
            assert row is not None
            assert row.day_used == 1
    finally:
        await reopened.dispose()


async def test_eleventh_job_is_deferred_without_spending_an_attempt(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    ids = []
    async with factory() as session:
        for _ in range(11):
            job = await enqueue(session, "gemini.call", {}, now=NOW, rate_key=KEY)
            ids.append(job.id)
        await session.commit()

    def limits_for(_key: str) -> Limits:
        return Limits(rpm=10)

    reserved: list[uuid.UUID] = []
    for worker in range(10):
        async with factory() as session:
            got = await reserve(session, f"w{worker}", IO, now=NOW, limits_for=limits_for)
            await session.commit()
            assert got is not None
            reserved.append(got.id)
    async with factory() as session:
        eleventh = await reserve(session, "w10", IO, now=NOW, limits_for=limits_for)
        await session.commit()
    assert eleventh is None

    async with factory() as session:
        deferred = await session.get(Job, (set(ids) - set(reserved)).pop())
        assert deferred is not None
        assert deferred.status == "queued"
        assert deferred.attempts == 0
        run_after = deferred.run_after.replace(tzinfo=UTC)  # SQLite devolve datetime naive (UTC)
        assert run_after > NOW
        assert run_after - NOW <= timedelta(seconds=7)


async def test_concurrency_limit_waits_for_complete(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        first = await enqueue(session, "gemini.call", {}, now=NOW, rate_key=KEY)
        second = await enqueue(session, "gemini.call", {}, now=NOW, rate_key=KEY)
        await session.commit()
        first_id, second_id = first.id, second.id

    def limits_for(_key: str) -> Limits:
        return Limits(concurrency=1)

    async with factory() as session:
        got_first = await reserve(session, "w1", IO, now=NOW, limits_for=limits_for)
        await session.commit()
    assert got_first is not None
    assert got_first.id == first_id

    async with factory() as session:
        blocked = await reserve(session, "w2", IO, now=NOW, limits_for=limits_for)
        await session.commit()
    assert blocked is None

    async with factory() as session:
        await complete(session, first_id, "w1", None, now=NOW)
        await session.commit()

    async with factory() as session:
        got_second = await reserve(session, "w2", IO, now=NOW, limits_for=limits_for)
        await session.commit()
    assert got_second is not None
    assert got_second.id == second_id


async def test_penalty_after_429_blocks_and_reports_remaining_wait(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await RateLimiter().on_rate_limited(session, KEY, 30, now=NOW)
        await session.commit()

    async with factory() as session:
        decision = await RateLimiter().acquire(
            session, KEY, Limits(rpm=10), now=NOW + timedelta(seconds=10)
        )
    assert not decision.allowed
    assert decision.reason == "penalty"
    assert abs(decision.wait_seconds - 20.0) < 1e-6

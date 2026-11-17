import asyncio
from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

import autochannel.jobs.handlers_dev  # noqa: F401  (registra test.echo)
from autochannel.api.events import EventBus
from autochannel.db.base import Base
from autochannel.jobs.queue import enqueue
from autochannel.jobs.worker import Worker

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_worker_publishes_leased_and_succeeded(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    bus = EventBus()
    subscription = bus.subscribe()
    async with factory() as session:
        await enqueue(session, "test.echo", {"x": 1}, now=NOW)
        await session.commit()

    worker = Worker(factory, poll_seconds=0.02, event_bus=bus)
    task = asyncio.create_task(worker.run())
    statuses: list[str] = []
    try:
        while "succeeded" not in statuses:
            event = await asyncio.wait_for(subscription.queue.get(), timeout=5)
            statuses.append(event.data["status"])
    finally:
        await worker.stop(grace_seconds=2)
        await task

    assert "leased" in statuses
    assert statuses[-1] == "succeeded"

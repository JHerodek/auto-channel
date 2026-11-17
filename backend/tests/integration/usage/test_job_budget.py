import asyncio
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.budget import Budget
from autochannel.db.models.job import Job
from autochannel.db.repositories import projects
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.jobs.worker import Worker
from autochannel.usage.service import record_usage

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@job_handler("test.paid_call")
async def _paid_call(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any] | None:
    await ctx.require_budget("veo", Decimal(str(payload["cost"])))
    return {"charged": True}


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_exceeded_cap_fails_the_job_without_retry(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal-x"})
        session.add(Budget(project_id=project.id, provider="veo", limit_usd=Decimal("1.00")))
        await record_usage(
            session,
            project_id=project.id,
            provider="veo",
            metric="api_calls",
            quantity=Decimal("1"),
            cost_usd=Decimal("0.50"),
            job_id=None,
            occurred_on=datetime.now(UTC).date(),
        )
        job = await enqueue(
            session, "test.paid_call", {"cost": "1.00"}, now=NOW, project_id=project.id
        )
        await session.commit()
        job_id = job.id

    worker = Worker(factory, poll_seconds=0.02)
    task = asyncio.create_task(worker.run())
    try:
        for _ in range(250):
            async with factory() as session:
                row = await session.get(Job, job_id)
                if row is not None and row.status == "failed":
                    break
            await asyncio.sleep(0.02)
    finally:
        await worker.stop(grace_seconds=2)
        await task

    async with factory() as session:
        row = (await session.execute(select(Job).where(Job.id == job_id))).scalar_one()

    assert row.status == "failed"
    assert row.attempts == 1
    assert row.error["code"] == "budget.exceeded"  # type: ignore[index]

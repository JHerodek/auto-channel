"""Falha definitiva de job aplica `fail` na produção (e só nela)."""

import asyncio
import uuid
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.repositories import projects
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import HANDLERS, JobContext
from autochannel.jobs.worker import Worker
from autochannel.pipeline import productions as production_service

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _permanent(_ctx: JobContext, _payload: dict[str, Any]) -> None:
    raise PermanentError("test.boom", "falhou de vez")


async def _transient(_ctx: JobContext, _payload: dict[str, Any]) -> None:
    raise RetryableError("test.flaky", "tente de novo")


async def _make_production(
    factory: async_sessionmaker[AsyncSession], status: str
) -> tuple[uuid.UUID, uuid.UUID]:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status=status,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(production)
        await session.commit()
        return project.id, production.id


async def _run_until_job_settles(
    factory: async_sessionmaker[AsyncSession], predicate: Callable[[Job], bool]
) -> None:
    worker = Worker(factory, poll_seconds=0.02)
    task = asyncio.create_task(worker.run())
    try:
        for _ in range(250):
            async with factory() as session:
                jobs = (await session.execute(select(Job))).scalars().all()
            if jobs and all(predicate(job) for job in jobs):
                return
            await asyncio.sleep(0.02)
        raise AssertionError("job não chegou ao estado esperado")
    finally:
        await worker.stop(grace_seconds=2)
        await task


async def _enqueue(
    factory: async_sessionmaker[AsyncSession],
    job_type: str,
    project_id: uuid.UUID,
    payload: dict[str, Any],
    **kwargs: Any,
) -> None:
    async with factory() as session:
        await enqueue(session, job_type, payload, now=NOW, project_id=project_id, **kwargs)
        await session.commit()


async def _production(factory: async_sessionmaker[AsyncSession], pid: uuid.UUID) -> Production:
    async with factory() as session:
        row = await session.get(Production, pid)
        assert row is not None
        return row


async def test_permanent_failure_fails_production_and_enables_retry(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(HANDLERS, "script.boom", _permanent)
    project_id, production_id = await _make_production(factory, "SCRIPTING")
    await _enqueue(factory, "script.boom", project_id, {"production_id": str(production_id)})

    await _run_until_job_settles(factory, lambda job: job.status == "failed")

    row = await _production(factory, production_id)
    assert row.status == "FAILED"
    assert row.failed_step == "script.boom"
    async with factory() as session:  # `retry` passa a ser aceito (SCRIPTING de novo)
        retried = await production_service.apply_event(
            session,
            project_id=project_id,
            production_id=production_id,
            event="retry",
            now=NOW,
        )
        await session.commit()
    assert retried.status == "SCRIPTING"


async def test_transient_failure_with_attempts_left_keeps_production(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(HANDLERS, "script.flaky", _transient)
    project_id, production_id = await _make_production(factory, "SCRIPTING")
    await _enqueue(
        factory,
        "script.flaky",
        project_id,
        {"production_id": str(production_id)},
        max_attempts=5,
    )

    # espera a 1ª tentativa falhar e o job voltar à fila com atraso
    async def retry_scheduled() -> bool:
        async with factory() as session:
            job = (await session.execute(select(Job))).scalar_one()
        return job.status == "queued" and job.attempts >= 1

    worker = Worker(factory, poll_seconds=0.02)
    task = asyncio.create_task(worker.run())
    try:
        for _ in range(250):
            if await retry_scheduled():
                break
            await asyncio.sleep(0.02)
        else:
            raise AssertionError("retry não agendado")
    finally:
        await worker.stop(grace_seconds=2)
        await task

    assert (await _production(factory, production_id)).status == "SCRIPTING"


async def test_dead_job_fails_production(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(HANDLERS, "script.flaky", _transient)
    project_id, production_id = await _make_production(factory, "SCRIPTING")
    await _enqueue(
        factory, "script.flaky", project_id, {"production_id": str(production_id)}, max_attempts=1
    )

    await _run_until_job_settles(factory, lambda job: job.status == "dead")

    assert (await _production(factory, production_id)).status == "FAILED"


async def test_archived_production_is_left_alone(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(HANDLERS, "script.boom", _permanent)
    project_id, production_id = await _make_production(factory, "ARCHIVED")
    await _enqueue(factory, "script.boom", project_id, {"production_id": str(production_id)})

    await _run_until_job_settles(factory, lambda job: job.status == "failed")

    assert (await _production(factory, production_id)).status == "ARCHIVED"


async def test_job_without_production_id_just_fails(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(HANDLERS, "script.boom", _permanent)
    project_id, production_id = await _make_production(factory, "SCRIPTING")
    await _enqueue(factory, "script.boom", project_id, {})

    await _run_until_job_settles(factory, lambda job: job.status == "failed")

    assert (await _production(factory, production_id)).status == "SCRIPTING"


async def test_job_failing_for_other_state_does_not_blow_up(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(HANDLERS, "seo.boom", _permanent)
    project_id, production_id = await _make_production(factory, "REVIEW")
    await _enqueue(factory, "seo.boom", project_id, {"production_id": str(production_id)})

    await _run_until_job_settles(factory, lambda job: job.status == "failed")

    assert (await _production(factory, production_id)).status == "REVIEW"

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.db.models.project import Project
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import sanitize_error_message
from autochannel.jobs.queue import enqueue, reserve
from autochannel.jobs.ratelimit import Limits
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.jobs.types import Capability
from autochannel.jobs.worker import Worker

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@job_handler("test.raises_domain_error")
async def _raises_domain_error(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any] | None:
    raise DomainError(code="project.not_found", title="Projeto não encontrado", status=404)


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _wait_for_status(
    factory: async_sessionmaker[AsyncSession], job_id: uuid.UUID, status: str
) -> Job:
    for _ in range(250):
        async with factory() as session:
            job = await session.get(Job, job_id)
            if job is not None and job.status == status:
                return job
        await asyncio.sleep(0.02)
    raise AssertionError(f"job não chegou a {status}")


async def test_domain_error_from_a_handler_fails_the_job_with_its_real_code(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        job = await enqueue(session, "test.raises_domain_error", {}, now=NOW)
        await session.commit()
        job_id = job.id

    worker = Worker(factory, poll_seconds=0.02)
    task = asyncio.create_task(worker.run())
    try:
        failed = await _wait_for_status(factory, job_id, "failed")
    finally:
        await worker.stop(grace_seconds=2)
        await task

    assert failed.error is not None
    assert failed.error["code"] == "project.not_found"
    assert failed.lease_owner is None


async def test_worker_survives_a_transient_database_error(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    async with factory() as session:
        job = await enqueue(session, "test.echo", {}, now=NOW)
        await session.commit()
        job_id = job.id

    import autochannel.jobs.handlers_dev  # noqa: F401  (registra test.echo)

    worker = Worker(factory, poll_seconds=0.02)
    original = worker._reserve_one
    calls = {"n": 0}

    async def flaky() -> Job | None:
        calls["n"] += 1
        if calls["n"] <= 2:
            raise RuntimeError("database is locked")
        return await original()

    monkeypatch.setattr(worker, "_reserve_one", flaky)
    task = asyncio.create_task(worker.run())
    try:
        await _wait_for_status(factory, job_id, "succeeded")
    finally:
        await worker.stop(grace_seconds=2)
        await task

    assert calls["n"] >= 3


async def test_saturated_rate_key_does_not_block_other_jobs(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    """25 jobs de um provedor com concorrência 1 (e um já em execução) não travam um job comum."""
    async with factory() as session:
        for _ in range(25):
            await enqueue(session, "test.echo", {}, now=NOW, rate_key="prov:flash")
        free = await enqueue(session, "test.echo", {}, now=NOW, priority=200)
        await session.commit()
        free_id = free.id

    def limits(_key: str) -> Limits:
        return Limits(concurrency=1)

    async with factory() as session:
        first = await reserve(session, "w1", {Capability.IO}, now=NOW, limits_for=limits)
        await session.commit()
    assert first is not None
    assert first.rate_key == "prov:flash"

    async with factory() as session:
        second = await reserve(session, "w2", {Capability.IO}, now=NOW, limits_for=limits)
        await session.commit()

    assert second is not None
    assert second.id == free_id


async def test_idempotency_key_is_scoped_to_its_project(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        first_project = Project(name="Um", slug="um")
        second_project = Project(name="Dois", slug="dois")
        session.add_all([first_project, second_project])
        await session.flush()
        job = await enqueue(
            session, "test.echo", {}, now=NOW, project_id=first_project.id, idempotency_key="k1"
        )
        same = await enqueue(
            session, "test.echo", {}, now=NOW, project_id=first_project.id, idempotency_key="k1"
        )
        assert same.id == job.id
        with pytest.raises(DomainError) as info:
            await enqueue(
                session,
                "test.echo",
                {},
                now=NOW,
                project_id=second_project.id,
                idempotency_key="k1",
            )
    assert info.value.code == "jobs.idempotency_conflict"


async def test_a_failed_job_releases_its_idempotency_key(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        first = await enqueue(session, "test.echo", {}, now=NOW, idempotency_key="redo")
        first.status = "failed"
        await session.flush()

        again = await enqueue(session, "test.echo", {}, now=NOW, idempotency_key="redo")
        await session.commit()

        rows = (await session.execute(select(Job))).scalars().all()

    assert again.id != first.id
    assert again.idempotency_key == "redo"
    assert len(rows) == 2


@pytest.mark.parametrize(
    ("raw", "expected_fragment"),
    [
        ("GET https://x.test/v1?key=AIzaSECRET&alt=json falhou", "key=***"),
        ("erro: Authorization Bearer abc.def-123 inválido", "Bearer ***"),
        ("token=abc123 expirou", "token=***"),
    ],
)
def test_sanitize_error_message_hides_secrets(raw: str, expected_fragment: str) -> None:
    cleaned = sanitize_error_message(raw)

    assert expected_fragment in cleaned
    for secret in ("SECRET", "abc123", "abc.def"):
        assert secret not in cleaned


def test_sanitize_error_message_truncates_long_text() -> None:
    cleaned = sanitize_error_message("x" * 2000)

    assert len(cleaned) == 500
    assert cleaned.endswith("…")


def test_oauth_authorization_header_is_redacted_like_bearer() -> None:
    # O upload da Meta envia `Authorization: OAuth <token>`; o token não pode ir para o erro.
    from autochannel.jobs.errors import sanitize_error_message

    message = sanitize_error_message(
        "falhou com Authorization: OAuth abc123-SECRET e Bearer xyz-SECRET"
    )
    assert "SECRET" not in message
    assert "OAuth ***" in message
    assert "Bearer ***" in message

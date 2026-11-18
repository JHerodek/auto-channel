"""Limite local (rpm/rpd) do LLM principal estourado: usa a reserva em vez de esperar."""

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.db.repositories import projects
from autochannel.jobs.queue import enqueue, reserve
from autochannel.jobs.ratelimit import LIMITS, Limits
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.jobs.types import Capability
from autochannel.jobs.worker import Worker
from autochannel.providers.overflow import ReserveOverflow
from autochannel.providers.registry import (
    ProviderRegistry,
    apply_limits,
    forced_reserve,
    provider_rate_key,
)
from autochannel.secrets.kek import kek_from_env
from autochannel.secrets.service import CredentialService
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
IO = {Capability.IO}
PRIMARY = "gemini:gemini-flash-latest"
OVH = "ovh_ai_endpoints:gpt-oss-120b"


@pytest.fixture(autouse=True)
def _limits() -> Iterator[None]:
    saved = dict(LIMITS)
    LIMITS["gemini"] = Limits(rpm=1)
    LIMITS["ovh_ai_endpoints"] = Limits(rpm=2)
    yield
    LIMITS.clear()
    LIMITS.update(saved)


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _project(factory: async_sessionmaker[AsyncSession], ai: dict[str, object]) -> uuid.UUID:
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        if ai:
            await SettingsService(session).put_layer(Scope.GLOBAL, None, "ai", ai)
        await session.commit()
        return project.id


async def _enqueue(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, count: int
) -> None:
    async with factory() as session:
        for index in range(count):
            await enqueue(
                session,
                "ideation.generate",
                {"i": index},
                now=NOW,
                project_id=project_id,
                rate_key=PRIMARY,
            )
        await session.commit()


async def _reserve(
    factory: async_sessionmaker[AsyncSession], overflowed: dict[uuid.UUID, str]
) -> Job | None:
    overflow = ReserveOverflow(kek_from_env(""))
    async with factory() as session:
        job = await reserve(session, "w1", IO, now=NOW, overflow=overflow, overflowed=overflowed)
        await session.commit()
        return job


async def test_local_limit_exhausted_uses_reserve(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    project_id = await _project(factory, {})
    await _enqueue(factory, project_id, 2)
    overflowed: dict[uuid.UUID, str] = {}
    first = await _reserve(factory, overflowed)  # consome a única ficha do Gemini
    second = await _reserve(factory, overflowed)  # Gemini sem ficha: vai para a reserva (OVH)
    assert first is not None
    assert second is not None
    assert first.id not in overflowed
    assert overflowed == {second.id: "ovh_ai_endpoints"}


async def test_without_enabled_reserve_job_still_waits(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    project_id = await _project(factory, {"reserve_ovh_enabled": False})
    await _enqueue(factory, project_id, 2)
    overflowed: dict[uuid.UUID, str] = {}
    assert await _reserve(factory, overflowed) is not None
    assert await _reserve(factory, overflowed) is None  # comportamento antigo: espera
    assert overflowed == {}


async def test_reserve_is_also_rate_limited(factory: async_sessionmaker[AsyncSession]) -> None:
    project_id = await _project(factory, {})
    await _enqueue(factory, project_id, 5)
    overflowed: dict[uuid.UUID, str] = {}
    got = [await _reserve(factory, overflowed) for _ in range(5)]
    # 1 ficha do Gemini + 2 do OVH (rpm=2); os outros 2 esperam (não furam o limitador).
    assert [job is not None for job in got] == [True, True, True, False, False]
    assert len(overflowed) == 2


async def test_registry_returns_only_forced_reserve(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    project_id = await _project(factory, {})
    async with factory() as session:
        registry = ProviderRegistry(
            CredentialService(session, kek_from_env("")),
            SettingsService(session),
            allow_fake=False,
        )
        token = forced_reserve.set("ovh_ai_endpoints")
        try:
            provider = await registry.llm(project_id)  # sem chave do Gemini: só a reserva serve
        finally:
            forced_reserve.reset(token)
        assert provider.name == "ovh_ai_endpoints"


async def test_apply_limits_and_key_helpers_unchanged() -> None:
    values = {"provider": "gemini", "model": "m", "rpm": 7, "rpd": None}
    apply_limits(values)
    assert LIMITS["gemini"] == Limits(rpm=7, rpd=None)
    assert provider_rate_key(values) == "gemini:m"


SEEN: dict[str, str | None] = {}


@job_handler("test.reserve_probe")
async def _probe(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    SEEN[str(payload["i"])] = forced_reserve.get()
    return {}


async def test_worker_hands_the_reserve_to_the_handler(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    project_id = await _project(factory, {})
    async with factory() as session:
        for index in range(2):
            await enqueue(
                session,
                "test.reserve_probe",
                {"i": index},
                now=NOW,
                project_id=project_id,
                rate_key=PRIMARY,
            )
        await session.commit()
    SEEN.clear()
    worker = Worker(factory, poll_seconds=0.02)
    task = asyncio.create_task(worker.run())
    try:
        for _ in range(250):
            if len(SEEN) == 2:
                break
            await asyncio.sleep(0.02)
    finally:
        await worker.stop(grace_seconds=2)
        await task
    # Um job usa o Gemini (sem reserva); o outro recebe a reserva e o contexto não vaza.
    assert sorted(SEEN.values(), key=str) == [None, "ovh_ai_endpoints"]
    assert forced_reserve.get() is None

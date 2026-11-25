"""Filtro por tipo na reserva (F6-T01a): o agente pega só `render.segment`."""

from datetime import UTC, datetime

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.jobs.queue import enqueue, reserve
from autochannel.jobs.types import Capability

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)
FFMPEG = {Capability.FFMPEG}
SEGMENT = frozenset({"render.segment"})


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _enqueue(
    factory: async_sessionmaker[AsyncSession], job_type: str, capability: Capability
) -> None:
    async with factory() as session:
        await enqueue(session, job_type, {}, now=NOW, required_capability=capability)
        await session.commit()


async def test_job_types_keeps_other_types_out(factory: async_sessionmaker[AsyncSession]) -> None:
    await _enqueue(factory, "render.assemble", Capability.FFMPEG)
    async with factory() as session:
        job = await reserve(session, "agent:x", FFMPEG, now=NOW, job_types=SEGMENT)
        await session.commit()
    assert job is None


async def test_job_types_picks_only_listed_type(factory: async_sessionmaker[AsyncSession]) -> None:
    await _enqueue(factory, "render.assemble", Capability.FFMPEG)
    await _enqueue(factory, "render.segment", Capability.FFMPEG)
    async with factory() as session:
        job = await reserve(session, "agent:x", FFMPEG, now=NOW, job_types=SEGMENT)
        await session.commit()
    assert job is not None
    assert job.type == "render.segment"


async def test_exclude_types_skips_segment(factory: async_sessionmaker[AsyncSession]) -> None:
    await _enqueue(factory, "render.segment", Capability.FFMPEG)
    async with factory() as session:
        job = await reserve(session, "inline:main", FFMPEG, now=NOW, exclude_types=SEGMENT)
        await session.commit()
    assert job is None


async def test_without_filters_behaviour_is_unchanged(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    await _enqueue(factory, "render.segment", Capability.FFMPEG)
    async with factory() as session:
        job = await reserve(session, "inline:main", FFMPEG, now=NOW)
        await session.commit()
    assert job is not None

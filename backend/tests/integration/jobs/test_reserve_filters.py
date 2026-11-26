import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.jobs.queue import enqueue, reserve
from autochannel.jobs.types import Capability

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
FFMPEG = {Capability.FFMPEG}


async def _factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _queue(factory: async_sessionmaker[AsyncSession], type_: str) -> uuid.UUID:
    async with factory() as session:
        job = await enqueue(session, type_, {}, now=NOW, required_capability=Capability.FFMPEG)
        await session.commit()
        return job.id


async def test_job_types_only_takes_listed_types(engine: AsyncEngine) -> None:
    factory = await _factory(engine)
    await _queue(factory, "render.assemble")
    async with factory() as session:
        job = await reserve(
            session, "agent:a", FFMPEG, now=NOW, job_types=frozenset({"render.segment"})
        )
        await session.commit()
    assert job is None


async def test_exclude_types_skips_listed_types(engine: AsyncEngine) -> None:
    factory = await _factory(engine)
    await _queue(factory, "render.segment")
    assemble_id = await _queue(factory, "render.assemble")
    async with factory() as session:
        job = await reserve(
            session, "inline:main", FFMPEG, now=NOW, exclude_types=frozenset({"render.segment"})
        )
        await session.commit()
    assert job is not None
    assert job.id == assemble_id


async def test_without_filters_behaviour_is_unchanged(engine: AsyncEngine) -> None:
    factory = await _factory(engine)
    queued_id = await _queue(factory, "render.assemble")
    async with factory() as session:
        job = await reserve(session, "inline:main", FFMPEG, now=NOW)
        await session.commit()
    assert job is not None
    assert job.id == queued_id

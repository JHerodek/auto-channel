from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from autochannel.agent.registry import any_agent_online
from autochannel.db.base import Base
from autochannel.db.models.render_agent import RenderAgent

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


async def _factory(engine: AsyncEngine) -> async_sessionmaker:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _add(factory: async_sessionmaker, name: str, seen: datetime | None, status: str) -> None:
    async with factory() as session:
        session.add(RenderAgent(name=name, token_hash=name * 8, capabilities=["ffmpeg"], slots=1,
                                last_seen_at=seen, status=status))  # fmt: skip
        await session.commit()


async def test_no_agents_is_offline(engine: AsyncEngine) -> None:
    factory = await _factory(engine)
    async with factory() as session:
        assert await any_agent_online(session, NOW) is False


async def test_recent_agent_is_online_stale_and_revoked_are_not(engine: AsyncEngine) -> None:
    factory = await _factory(engine)
    await _add(factory, "stale", NOW - timedelta(seconds=120), "offline")
    await _add(factory, "revoked", NOW - timedelta(seconds=5), "revoked")
    async with factory() as session:
        assert await any_agent_online(session, NOW) is False
    await _add(factory, "fresh", NOW - timedelta(seconds=10), "online")
    async with factory() as session:
        assert await any_agent_online(session, NOW) is True

"""Cada banco de mídia gasta o balde da própria cota, não o do outro."""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.rate_bucket import RateBucket
from autochannel.jobs.ratelimit import LIMITS, Limits
from autochannel.providers.llm.errors import RateLimitedError
from autochannel.providers.stock.port import STOCK_PROVIDER_RATE_KEYS, StockCandidate
from autochannel.providers.stock.throttle import ThrottledStockProvider

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


class _Inner:
    def __init__(self, name: str, error: Exception | None = None) -> None:
        self.name = name
        self.error = error
        self.calls = 0

    async def search(self, query: str, **_: object) -> list[StockCandidate]:
        self.calls += 1
        if self.error:
            raise self.error
        return []

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        return dest


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def _sleep(_: float) -> None:
    return None


def _wrap(inner: _Inner, factory: async_sessionmaker[AsyncSession]) -> ThrottledStockProvider:
    return ThrottledStockProvider(
        inner,
        STOCK_PROVIDER_RATE_KEYS[inner.name],
        factory,
        sleep=_sleep,
        clock=lambda: NOW,
    )


async def test_each_provider_uses_its_own_bucket(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(LIMITS, "pexels", Limits(rpm=200))
    monkeypatch.setitem(LIMITS, "pixabay", Limits(rpm=100))
    pexels, pixabay = _Inner("pexels"), _Inner("pixabay")
    await _wrap(pexels, factory).search("a", min_width=1, orientation="landscape")
    await _wrap(pixabay, factory).search("a", min_width=1, orientation="landscape")

    async with factory() as session:
        pexels_bucket = await session.get(RateBucket, "pexels:default")
        pixabay_bucket = await session.get(RateBucket, "pixabay:default")
    assert pexels_bucket is not None
    assert pixabay_bucket is not None
    assert pexels_bucket.day_used == 1
    assert pixabay_bucket.day_used == 1
    assert pixabay_bucket.limits["rpm"] == 100  # cota do Pixabay, não a do Pexels


async def test_exhausted_daily_quota_raises_rate_limited_without_calling(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(LIMITS, "pixabay", Limits(rpm=100, rpd=1))
    inner = _Inner("pixabay")
    provider = _wrap(inner, factory)
    await provider.search("a", min_width=1, orientation="landscape")
    with pytest.raises(RateLimitedError):
        await provider.search("a", min_width=1, orientation="landscape")
    assert inner.calls == 1


async def test_429_penalizes_only_that_providers_bucket(
    factory: async_sessionmaker[AsyncSession], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(LIMITS, "pixabay", Limits(rpm=100))
    provider = _wrap(_Inner("pixabay", RateLimitedError(30)), factory)
    with pytest.raises(RateLimitedError):
        await provider.search("a", min_width=1, orientation="landscape")
    async with factory() as session:
        bucket = await session.get(RateBucket, "pixabay:default")
        assert bucket is not None
        assert bucket.penalty_until is not None
        assert await session.get(RateBucket, "pexels:default") is None

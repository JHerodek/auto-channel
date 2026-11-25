"""Cache de buscas de stock persistido no SQLite: sobrevive a reinício e expira em 24 h."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.stock_search_cache import StockSearchCache
from autochannel.providers.stock.cache import CachedStockProvider
from autochannel.providers.stock.port import StockCandidate

T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def _candidate(external_id: str) -> StockCandidate:
    return StockCandidate(
        external_id=external_id,
        preview_url="",
        download_url="https://cdn.example/v.mp4",
        width=1280,
        height=720,
        duration_s=5.0,
        author="Ana",
        page_url="https://example/v",
        license="Pixabay Content License",
        attribution_required=False,
        provider="pixabay",
    )


class _Counting:
    name = "pixabay"

    def __init__(self) -> None:
        self.calls = 0

    async def search(self, query: str, **_: object) -> list[StockCandidate]:
        self.calls += 1
        return [_candidate(f"{query}-{self.calls}")]

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        return dest


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


def _provider(
    inner: _Counting, factory: async_sessionmaker[AsyncSession], now: list[datetime]
) -> CachedStockProvider:
    # `store` novo a cada instância: simula um processo reiniciado (memória vazia)
    return CachedStockProvider(inner, clock=lambda: now[0], session_factory=factory)


async def test_cache_survives_a_restart(factory: async_sessionmaker[AsyncSession]) -> None:
    now = [T0]
    first = _Counting()
    found = await _provider(first, factory, now).search("Lake", min_width=720, orientation="x")

    second = _Counting()
    again = await _provider(second, factory, now).search(" lake ", min_width=720, orientation="x")

    assert second.calls == 0
    assert again == found


async def test_cache_key_separates_parameters(factory: async_sessionmaker[AsyncSession]) -> None:
    now = [T0]
    inner = _Counting()
    provider = _provider(inner, factory, now)

    await provider.search("lake", min_width=720, orientation="landscape")
    await provider.search("lake", min_width=1080, orientation="landscape")
    await provider.search("lake", min_width=720, orientation="portrait")

    assert inner.calls == 3


async def test_expired_entry_is_refetched_and_old_rows_are_purged(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    now = [T0]
    inner = _Counting()
    provider = _provider(inner, factory, now)
    await provider.search("old", min_width=720, orientation="x")

    now[0] = T0 + timedelta(hours=24, minutes=1)
    await provider.search("new", min_width=720, orientation="x")
    await provider.search("old", min_width=720, orientation="x")

    assert inner.calls == 3
    async with factory() as session:
        count = await session.scalar(select(func.count()).select_from(StockSearchCache))
    assert count == 2  # "old" renovado e "new"; nada vencido sobrou

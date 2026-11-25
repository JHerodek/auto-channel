"""Cache de 24 h das buscas de stock (exigência da API do Pixabay)."""

import contextlib
from collections import OrderedDict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from autochannel.providers.stock.cache import CachedStockProvider
from autochannel.providers.stock.port import StockCandidate

T0 = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


def _candidate(external_id: str) -> StockCandidate:
    return StockCandidate(
        external_id=external_id,
        preview_url="https://cdn.example/p.jpg",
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

    async def search(
        self, query: str, *, min_width: int, orientation: str, per_page: int = 10
    ) -> list[StockCandidate]:
        self.calls += 1
        return [_candidate(f"{query}-{self.calls}")]

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        return dest


async def test_same_search_within_24h_is_served_from_the_cache() -> None:
    inner = _Counting()
    now = [T0]
    cached = CachedStockProvider(inner, clock=lambda: now[0], store=OrderedDict())

    first = await cached.search("Flores", min_width=720, orientation="landscape")
    now[0] = T0 + timedelta(hours=23)
    second = await cached.search(" flores ", min_width=720, orientation="landscape")

    assert inner.calls == 1
    assert first == second


async def test_cache_expires_after_24h_and_depends_on_the_parameters() -> None:
    inner = _Counting()
    now = [T0]
    cached = CachedStockProvider(inner, clock=lambda: now[0], store=OrderedDict())
    await cached.search("flores", min_width=720, orientation="landscape")

    await cached.search("flores", min_width=1280, orientation="landscape")  # outro parâmetro
    assert inner.calls == 2

    now[0] = T0 + timedelta(hours=24, seconds=1)
    await cached.search("flores", min_width=720, orientation="landscape")  # expirou
    assert inner.calls == 3


async def test_a_failed_search_is_not_cached() -> None:
    class _Failing(_Counting):
        async def search(
            self, query: str, *, min_width: int, orientation: str, per_page: int = 10
        ) -> list[StockCandidate]:
            self.calls += 1
            raise RuntimeError("falhou")

    inner = _Failing()
    cached = CachedStockProvider(inner, clock=lambda: T0, store=OrderedDict())
    for _ in range(2):
        with contextlib.suppress(RuntimeError):
            await cached.search("x", min_width=720, orientation="landscape")
    assert inner.calls == 2

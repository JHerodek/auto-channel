"""Composto de stock (F3-T09, passo 2): Pexels e Pixabay juntos; se um falha, o outro responde."""

import asyncio
from pathlib import Path

import pytest

from autochannel.providers.llm.errors import RateLimitedError
from autochannel.providers.stock.multi import MultiStockProvider
from autochannel.providers.stock.port import StockCandidate


def _candidate(provider: str, external_id: str) -> StockCandidate:
    return StockCandidate(
        external_id=external_id,
        preview_url="https://example.invalid/p.jpg",
        download_url="https://example.invalid/v.mp4",
        width=1920,
        height=1080,
        duration_s=8.0,
        author="autor",
        page_url="https://example.invalid/page",
        license="Licença de teste",
        attribution_required=False,
        provider=provider,
    )


class _Stock:
    def __init__(self, name: str, results: list[StockCandidate] | Exception) -> None:
        self.name = name
        self._results = results
        self.calls = 0

    async def search(
        self, query: str, *, min_width: int, orientation: str, per_page: int = 10
    ) -> list[StockCandidate]:
        self.calls += 1
        if isinstance(self._results, Exception):
            raise self._results
        return self._results

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        await asyncio.to_thread(dest.write_bytes, b"x")
        return dest


async def test_results_from_both_providers_are_joined() -> None:
    pexels = _Stock("pexels", [_candidate("pexels", "p1")])
    pixabay = _Stock("pixabay", [_candidate("pixabay", "x1")])
    multi = MultiStockProvider([pexels, pixabay])  # type: ignore[list-item]

    found = await multi.search("sono", min_width=1280, orientation="landscape")

    assert [c.external_id for c in found] == ["p1", "x1"]
    assert pexels.calls == 1
    assert pixabay.calls == 1


async def test_when_one_provider_is_rate_limited_the_other_still_answers() -> None:
    pexels = _Stock("pexels", RateLimitedError("limite"))
    pixabay = _Stock("pixabay", [_candidate("pixabay", "x1")])
    multi = MultiStockProvider([pexels, pixabay])  # type: ignore[list-item]

    found = await multi.search("sono", min_width=1280, orientation="landscape")

    assert [c.external_id for c in found] == ["x1"]


async def test_error_is_raised_only_when_nobody_answers(tmp_path: Path) -> None:
    multi = MultiStockProvider(
        [_Stock("pexels", RateLimitedError("a")), _Stock("pixabay", RateLimitedError("b"))]  # type: ignore[list-item]
    )

    with pytest.raises(RateLimitedError):
        await multi.search("sono", min_width=1280, orientation="landscape")


async def test_download_goes_to_the_provider_that_returned_the_candidate(tmp_path: Path) -> None:
    pexels = _Stock("pexels", [])
    pixabay = _Stock("pixabay", [])
    multi = MultiStockProvider([pexels, pixabay])  # type: ignore[list-item]

    dest = await multi.download(_candidate("pixabay", "x1"), tmp_path / "clip.mp4")

    assert dest.read_bytes() == b"x"

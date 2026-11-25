from pathlib import Path

import httpx
import pytest

from autochannel.providers.llm.errors import (
    ProviderAuthError,
    ProviderRequestError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.stock.pexels import PexelsProvider
from autochannel.providers.stock.pixabay import PixabayProvider
from autochannel.providers.stock.port import StockCandidate

SECRET = "secret-key-1234"  # noqa: S105 - fake test key


def _candidate(url: str) -> StockCandidate:
    return StockCandidate(
        external_id="1",
        preview_url="",
        download_url=url,
        width=1280,
        height=720,
        duration_s=5,
        author="a",
        page_url="",
        license="x",
        attribution_required=False,
    )


def _providers(transport: httpx.MockTransport) -> list[PexelsProvider | PixabayProvider]:
    return [
        PexelsProvider(SECRET, transport=transport),
        PixabayProvider(SECRET, transport=transport),
    ]


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (429, RateLimitedError),
        (401, ProviderAuthError),
        (403, ProviderAuthError),
        (404, ProviderRequestError),
        (500, ProviderUnavailableError),
        (503, ProviderUnavailableError),
    ],
)
async def test_download_status_errors_are_provider_errors(
    status: int, expected: type[Exception], tmp_path: Path
) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(status))
    for provider in _providers(transport):
        dest = tmp_path / f"{provider.name}.mp4"
        url = f"https://cdn.example/clip.mp4?key={SECRET}"
        with pytest.raises(expected) as info:
            await provider.download(_candidate(url), dest)
        assert SECRET not in str(info.value)
        assert not dest.exists()


async def test_download_rate_limit_carries_retry_after(tmp_path: Path) -> None:
    transport = httpx.MockTransport(
        lambda request: httpx.Response(429, headers={"Retry-After": "7"})
    )
    with pytest.raises(RateLimitedError) as info:
        await PexelsProvider(SECRET, transport=transport).download(
            _candidate("https://cdn.example/c.mp4"), tmp_path / "c.mp4"
        )
    assert info.value.retry_after_s == 7.0


async def test_download_network_error_does_not_leak_url(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"failed {request.url}")

    provider = PixabayProvider(SECRET, transport=httpx.MockTransport(handler))
    dest = tmp_path / "c.mp4"
    with pytest.raises(ProviderUnavailableError) as info:
        await provider.download(_candidate(f"https://cdn.example/c.mp4?key={SECRET}"), dest)
    assert SECRET not in str(info.value)
    assert not dest.exists()


async def test_download_success_writes_file(tmp_path: Path) -> None:
    transport = httpx.MockTransport(lambda request: httpx.Response(200, content=b"abc"))
    for provider in _providers(transport):
        dest = tmp_path / f"{provider.name}.mp4"
        assert await provider.download(_candidate("https://cdn.example/c.mp4"), dest) == dest
        assert dest.read_bytes() == b"abc"

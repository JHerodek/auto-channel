from typing import Any

import httpx
import pytest

from autochannel.providers.llm.errors import ProviderAuthError, RateLimitedError
from autochannel.providers.stock.pexels import PexelsProvider, pick_variant

SEARCH_BODY: dict[str, Any] = {
    "videos": [
        {
            "id": 101,
            "duration": 12,
            "image": "https://img.example/101.jpg",
            "url": "https://www.pexels.com/video/101/",
            "user": {"name": "Ana"},
            "video_files": [
                {"width": 640, "height": 360, "link": "https://files.example/640.mp4"},
                {"width": 1280, "height": 720, "link": "https://files.example/1280.mp4"},
                {"width": 3840, "height": 2160, "link": "https://files.example/3840.mp4"},
            ],
        }
    ]
}


def _provider(handler: Any) -> PexelsProvider:
    return PexelsProvider("test-key-0000", transport=httpx.MockTransport(handler))


def test_variant_is_the_smallest_one_wide_enough() -> None:
    files = [
        {"width": 640, "link": "a"},
        {"width": 1280, "link": "b"},
        {"width": 3840, "link": "c"},
    ]
    assert pick_variant(files, min_width=1280)["link"] == "b"  # type: ignore[index]


def test_no_wide_enough_variant_takes_the_largest() -> None:
    files = [{"width": 640, "link": "a"}, {"width": 1000, "link": "b"}]
    assert pick_variant(files, min_width=1920)["link"] == "b"  # type: ignore[index]


async def test_search_picks_720p_variant_and_sends_key_without_bearer() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=SEARCH_BODY)

    candidates = await _provider(handler).search("sono", min_width=1280, orientation="landscape")
    assert len(candidates) == 1
    assert candidates[0].width == 1280
    assert candidates[0].download_url == "https://files.example/1280.mp4"
    assert candidates[0].attribution_required is True
    assert seen[0].headers["Authorization"] == "test-key-0000"
    assert "Bearer" not in seen[0].headers["Authorization"]


async def test_429_becomes_rate_limited() -> None:
    provider = _provider(lambda _r: httpx.Response(429, headers={"Retry-After": "9"}))
    with pytest.raises(RateLimitedError) as info:
        await provider.search("sono", min_width=1280, orientation="landscape")
    assert info.value.retry_after_s == 9.0


async def test_401_becomes_auth_error() -> None:
    provider = _provider(lambda _r: httpx.Response(401, json={"error": "bad"}))
    with pytest.raises(ProviderAuthError):
        await provider.search("sono", min_width=1280, orientation="landscape")

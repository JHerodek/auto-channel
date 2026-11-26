from typing import Any

import httpx
import pytest

from autochannel.providers.llm.errors import RateLimitedError
from autochannel.providers.stock.multi import MultiStockProvider
from autochannel.providers.stock.pixabay import LICENSE, PixabayProvider, pick_variant

HIT: dict[str, Any] = {
    "id": 4321,
    "duration": 12,
    "user": "fotografo",
    "pageURL": "https://pixabay.com/videos/id-4321/",
    "videos": {
        "large": {"url": "https://cdn.example/large.mp4", "width": 1920, "height": 1080},
        "medium": {"url": "https://cdn.example/medium.mp4", "width": 1280, "height": 720},
        "small": {"url": "https://cdn.example/small.mp4", "width": 640, "height": 360},
        "tiny": {"url": "", "width": 320, "height": 180},
    },
}


def _transport(status: int = 200, body: dict[str, Any] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.params["key"] == "test-key-0000"
        return httpx.Response(status, json=body or {"hits": [HIT]})

    return httpx.MockTransport(handler)


def _picked_width(min_width: int) -> object:
    variant = pick_variant(HIT["videos"], min_width)
    assert variant is not None
    return variant["width"]


def test_variant_is_the_smallest_one_wide_enough() -> None:
    assert _picked_width(1280) == 1280
    assert _picked_width(1000) == 1280


def test_when_nothing_is_wide_enough_the_largest_is_used() -> None:
    assert _picked_width(4000) == 1920


async def test_search_maps_hits_without_attribution() -> None:
    provider = PixabayProvider("test-key-0000", transport=_transport())

    found = await provider.search("calm night", min_width=720, orientation="landscape")

    assert len(found) == 1
    assert found[0].download_url == "https://cdn.example/medium.mp4"
    assert found[0].license == LICENSE
    assert found[0].attribution_required is False
    assert found[0].provider == "pixabay"


async def test_rate_limit_is_reported_as_rate_limited() -> None:
    provider = PixabayProvider("test-key-0000", transport=_transport(status=429))

    with pytest.raises(RateLimitedError):
        await provider.search("calm night", min_width=720, orientation="landscape")


async def test_composite_keeps_working_when_one_provider_fails() -> None:
    class Broken:
        name = "pexels"

        async def search(self, *args: object, **kwargs: object) -> list[object]:
            raise RateLimitedError(None)

    healthy = PixabayProvider("test-key-0000", transport=_transport())
    composite = MultiStockProvider([Broken(), healthy])  # type: ignore[list-item]

    found = await composite.search("calm night", min_width=720, orientation="landscape")

    assert [c.provider for c in found] == ["pixabay"]


async def test_client_error_is_a_provider_error_and_the_composite_falls_back() -> None:
    from autochannel.providers.llm.errors import ProviderRequestError

    bad = PixabayProvider("test-key-0000", transport=_transport(status=400))
    with pytest.raises(ProviderRequestError):
        await bad.search("calm night", min_width=720, orientation="landscape")

    class Other:
        name = "pexels"

        async def search(self, *args: object, **kwargs: object) -> list[object]:
            return []

    composite = MultiStockProvider([bad, PixabayProvider("test-key-0000", transport=_transport())])
    found = await composite.search("calm night", min_width=720, orientation="landscape")
    assert [c.provider for c in found] == ["pixabay"]


async def test_not_found_does_not_crash_the_composite() -> None:
    failing = PixabayProvider("test-key-0000", transport=_transport(status=404))
    healthy = PixabayProvider("test-key-0000", transport=_transport())
    composite = MultiStockProvider([failing, healthy])
    assert len(await composite.search("x", min_width=720, orientation="landscape")) == 1


async def test_composite_also_survives_a_raw_http_error() -> None:
    class Raw:
        name = "pexels"

        async def search(self, *args: object, **kwargs: object) -> list[object]:
            raise httpx.ReadError("boom")

    healthy = PixabayProvider("test-key-0000", transport=_transport())
    composite = MultiStockProvider([Raw(), healthy])  # type: ignore[list-item]
    assert len(await composite.search("x", min_width=720, orientation="landscape")) == 1


async def test_long_query_is_truncated_to_the_api_limit() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.params["q"])
        return httpx.Response(200, json={"hits": []})

    provider = PixabayProvider("test-key-0000", transport=httpx.MockTransport(handler))
    await provider.search("a" * 300, min_width=720, orientation="landscape")
    assert len(seen[0]) == 100


async def test_preview_is_the_documented_thumbnail_of_a_variant() -> None:
    with_thumb = {
        **HIT,
        "videos": {
            **HIT["videos"],
            "small": {**HIT["videos"]["medium"], "thumbnail": "https://cdn.example/small.jpg"},
            "large": {**HIT["videos"]["medium"], "thumbnail": "https://cdn.example/large.jpg"},
        },
    }
    provider = PixabayProvider("test-key-0000", transport=_transport(body={"hits": [with_thumb]}))
    found = await provider.search("x", min_width=720, orientation="landscape")
    assert found[0].preview_url == "https://cdn.example/small.jpg"  # a menor serve de prévia


async def test_preview_is_empty_when_the_api_gives_no_thumbnail() -> None:
    """`picture_id` não consta na API de vídeos: nada de URL inventada a partir dele."""
    legacy = PixabayProvider(
        "test-key-0000", transport=_transport(body={"hits": [{**HIT, "picture_id": "123456"}]})
    )
    found = await legacy.search("x", min_width=720, orientation="landscape")
    assert found[0].preview_url == ""

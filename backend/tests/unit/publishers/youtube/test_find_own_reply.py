"""Anti-duplicata de resposta do YouTube: paginação de `comments.list` (MockTransport)."""

from typing import Any

import httpx

from autochannel.publishers.youtube.comments import MAX_REPLY_PAGES, find_own_reply
from autochannel.publishers.youtube.upload import UploadAuth

STUB_CREDENTIAL = "test-key-0000"  # valor inventado, só para os testes


def _reply(reply_id: str, text: str, channel: str = "UC-own") -> dict[str, Any]:
    return {
        "id": reply_id,
        "snippet": {"authorChannelId": {"value": channel}, "textOriginal": text},
    }


def _client(pages: list[list[dict[str, Any]]], tokens: list[str | None]) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        token = request.url.params.get("pageToken")
        tokens.append(token)
        index = 0 if token is None else int(token)
        body: dict[str, Any] = {"items": pages[index]}
        if index + 1 < len(pages):
            body["nextPageToken"] = str(index + 1)
        return httpx.Response(200, json=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_follows_pages_until_found_and_reserves_quota_per_extra_page() -> None:
    pages = [[_reply("a", "outra")], [_reply("b", "Oi", "UC-other")], [_reply("c", "Oi")]]
    tokens: list[str | None] = []
    reserved: list[int] = []

    async def reserve() -> None:
        reserved.append(1)

    found = await find_own_reply(
        _client(pages, tokens),
        UploadAuth(token=STUB_CREDENTIAL, renew=None),
        "top-1",
        "UC-own",
        "Oi",
        before_next_page=reserve,
    )

    assert found == "c"
    assert tokens == [None, "1", "2"]
    assert len(reserved) == 2  # a 1ª página é reservada pelo chamador


async def test_stops_at_the_page_cap() -> None:
    pages = [[_reply(f"r{i}", "outra")] for i in range(MAX_REPLY_PAGES + 3)]
    tokens: list[str | None] = []

    found = await find_own_reply(
        _client(pages, tokens),
        UploadAuth(token=STUB_CREDENTIAL, renew=None),
        "top-1",
        "UC-own",
        "Oi",
    )

    assert found is None
    assert len(tokens) == MAX_REPLY_PAGES


async def test_returns_none_when_pages_end() -> None:
    tokens: list[str | None] = []
    found = await find_own_reply(
        _client([[_reply("a", "x")], []], tokens),
        UploadAuth(token=STUB_CREDENTIAL, renew=None),
        "top-1",
        "UC-own",
        "Oi",
    )
    assert found is None
    assert len(tokens) == 2

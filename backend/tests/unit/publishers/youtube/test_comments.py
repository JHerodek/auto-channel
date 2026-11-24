"""Comentários do YouTube com `httpx.MockTransport`: nada de rede real."""

import json
from typing import Any

import httpx
import pytest

from autochannel.publishers.errors import QuotaExceededError
from autochannel.publishers.youtube.comments import (
    CommentsDisabledError,
    fetch_new_comments,
    insert_reply,
    parse_comment,
    parse_threads,
)
from autochannel.publishers.youtube.upload import UploadAuth


def _comment(comment_id: str, text: str) -> dict[str, Any]:
    return {
        "id": comment_id,
        "snippet": {
            "authorDisplayName": "Espectadora",
            "authorChannelId": {"value": "UC-fa"},
            "textDisplay": text,
            "likeCount": 2,
            "publishedAt": "2026-11-20T10:00:00Z",
        },
    }


def _thread(comment_id: str, text: str) -> dict[str, Any]:
    return {"snippet": {"topLevelComment": _comment(comment_id, text)}}


async def _no_quota_check() -> None:
    return None


STUB_CREDENTIAL = "test-key-0000"  # valor inventado, só para os testes
OLD_CREDENTIAL = "test-key-old"


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_parse_threads_keeps_plain_text_and_replies() -> None:
    payload = {
        "items": [
            {
                "snippet": {"topLevelComment": _comment("top-1", "<b>oi</b> & tchau")},
                "replies": {"comments": [_comment("reply-1", "resposta")]},
            }
        ]
    }

    records = parse_threads(payload)

    assert [record.external_id for record in records] == ["top-1", "reply-1"]
    assert records[0].text == "<b>oi</b> & tchau"  # texto puro, sem tratar HTML
    assert records[1].parent_external_id == "top-1"
    assert records[0].published_at.year == 2026


async def test_fetch_pages_until_a_known_comment_and_counts_each_page() -> None:
    seen: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        params = dict(request.url.params)
        seen.append(params)
        assert request.headers["Authorization"] == f"Bearer {STUB_CREDENTIAL}"
        if "pageToken" not in params:
            body = {
                "items": [_thread("c3", "novo"), _thread("c2", "novo também")],
                "nextPageToken": "p2",
            }
        else:
            body = {"items": [_thread("c1", "já visto"), _thread("c0", "antigo")]}
        return httpx.Response(200, json=body)

    calls = 0

    async def count_page() -> None:
        nonlocal calls
        calls += 1

    records = await fetch_new_comments(
        _client(handler),
        UploadAuth(token=STUB_CREDENTIAL, renew=None),
        "vid-1",
        {"c1"},
        before_page=count_page,
    )

    assert [record.external_id for record in records] == ["c3", "c2"]
    assert calls == 2
    assert seen[0]["videoId"] == "vid-1"
    assert seen[0]["order"] == "time"
    assert seen[0]["textFormat"] == "plainText"
    assert seen[1]["pageToken"] == "p2"


async def test_disabled_comments_raise_a_dedicated_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        body = {"error": {"errors": [{"reason": "commentsDisabled"}]}}
        return httpx.Response(403, json=body)

    with pytest.raises(CommentsDisabledError):
        await fetch_new_comments(
            _client(handler),
            UploadAuth(token=STUB_CREDENTIAL, renew=None),
            "vid-1",
            set(),
            before_page=_no_quota_check,
        )


async def test_quota_exceeded_is_reported_as_quota_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}})

    with pytest.raises(QuotaExceededError):
        await fetch_new_comments(
            _client(handler),
            UploadAuth(token=STUB_CREDENTIAL, renew=None),
            "vid-1",
            set(),
            before_page=_no_quota_check,
        )


async def test_expired_token_is_renewed_once_and_the_request_repeats() -> None:
    tokens: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        token = request.headers["Authorization"]
        tokens.append(token)
        if token == f"Bearer {OLD_CREDENTIAL}":
            return httpx.Response(401, json={})
        return httpx.Response(200, json={"items": []})

    async def renew() -> str:
        return "novo"

    auth = UploadAuth(token=OLD_CREDENTIAL, renew=renew)
    records = await fetch_new_comments(
        _client(handler), auth, "vid-1", set(), before_page=_no_quota_check
    )

    assert records == []
    assert tokens == [f"Bearer {OLD_CREDENTIAL}", "Bearer novo"]


async def test_insert_reply_posts_parent_and_text_and_returns_new_id() -> None:
    sent: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent["body"] = json.loads(request.content)
        sent["part"] = request.url.params["part"]
        return httpx.Response(200, json={"id": "reply-9"})

    new_id = await insert_reply(
        _client(handler), UploadAuth(token=STUB_CREDENTIAL, renew=None), "top-1", "Obrigado!"
    )

    assert new_id == "reply-9"
    assert sent["part"] == "snippet"
    assert sent["body"] == {"snippet": {"parentId": "top-1", "textOriginal": "Obrigado!"}}


def test_text_comes_from_text_display_even_when_original_is_absent() -> None:
    # Comentário de terceiro: a API não devolve `textOriginal`; o texto vem de `textDisplay`.
    record = parse_comment(
        {
            "id": "c-terceiro",
            "snippet": {
                "authorDisplayName": "Outra pessoa",
                "authorChannelId": {"value": "UC-outra"},
                "textDisplay": "quero morrer",
                "likeCount": 0,
                "publishedAt": "2026-11-20T10:00:00Z",
            },
        }
    )
    assert record.text == "quero morrer"

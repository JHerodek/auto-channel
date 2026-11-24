"""Playlists do YouTube com `httpx.MockTransport`: criar uma vez, depois só adicionar."""

import json
from typing import Any

import httpx

from autochannel.publishers.youtube.playlists import add_video, ensure_playlist
from autochannel.publishers.youtube.upload import UploadAuth

STUB_CREDENTIAL = "test-key-0000"  # valor inventado, só para os testes
OLD_CREDENTIAL = "test-key-old"


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_ensure_playlist_creates_once_and_reuses_the_saved_id() -> None:
    created: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        created.append(json.loads(request.content))
        return httpx.Response(200, json={"id": "PL-1"})

    auth = UploadAuth(token=STUB_CREDENTIAL, renew=None)
    async with _client(handler) as client:
        first, was_created = await ensure_playlist(
            client, auth, title="Sono em 3 passos", known_id=None
        )
        second, was_created_again = await ensure_playlist(
            client, auth, title="Sono em 3 passos", known_id=first
        )

    assert (first, was_created) == ("PL-1", True)
    assert (second, was_created_again) == ("PL-1", False)
    assert len(created) == 1  # a segunda chamada não criou nada
    assert created[0]["status"] == {"privacyStatus": "public"}
    assert created[0]["snippet"]["title"] == "Sono em 3 passos"


async def test_add_video_inserts_a_playlist_item_for_the_video() -> None:
    sent: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent["body"] = json.loads(request.content)
        return httpx.Response(200, json={"id": "item-7"})

    async with _client(handler) as client:
        item_id = await add_video(
            client,
            UploadAuth(token=STUB_CREDENTIAL, renew=None),
            playlist_id="PL-1",
            video_id="vid-1",
        )

    assert item_id == "item-7"
    assert sent["body"]["snippet"] == {
        "playlistId": "PL-1",
        "resourceId": {"kind": "youtube#video", "videoId": "vid-1"},
    }

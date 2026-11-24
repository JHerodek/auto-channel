"""Playlists do YouTube por série (F3-T08): criar a playlist e adicionar um vídeo.

Custo em cota: `playlists.insert` = 50 e `playlistItems.insert` = 50 (QuotaRule). O id da
playlist fica em `series.playlist_refs["youtube"]`; quem grava é o job `publish.playlist`.
"""

from typing import Any

import httpx

from autochannel.publishers.youtube.comments import send_authorized
from autochannel.publishers.youtube.upload import UploadAuth, raise_for_status

PLAYLISTS_URL = "https://www.googleapis.com/youtube/v3/playlists"
PLAYLIST_ITEMS_URL = "https://www.googleapis.com/youtube/v3/playlistItems"
MAX_TITLE_CHARS = 150  # limite do YouTube para o título da playlist


def _id_of(response: httpx.Response) -> str:
    if response.status_code not in (200, 201):
        raise_for_status(response)
    body: dict[str, Any] = response.json()
    return str(body["id"])


async def create_playlist(client: httpx.AsyncClient, auth: UploadAuth, *, title: str) -> str:
    response = await send_authorized(
        client,
        auth,
        "POST",
        PLAYLISTS_URL,
        params={"part": "snippet,status"},
        json={
            "snippet": {"title": title.strip()[:MAX_TITLE_CHARS] or "Série"},
            "status": {"privacyStatus": "public"},
        },
    )
    return _id_of(response)


async def ensure_playlist(
    client: httpx.AsyncClient, auth: UploadAuth, *, title: str, known_id: str | None
) -> tuple[str, bool]:
    """Usa a playlist já gravada na série; sem ela, cria uma. Devolve (id, criada_agora)."""
    if known_id:
        return known_id, False
    return await create_playlist(client, auth, title=title), True


async def add_video(
    client: httpx.AsyncClient, auth: UploadAuth, *, playlist_id: str, video_id: str
) -> str:
    """Adiciona o vídeo à playlist (`playlistItems.insert`) e devolve o id do item."""
    response = await send_authorized(
        client,
        auth,
        "POST",
        PLAYLIST_ITEMS_URL,
        params={"part": "snippet"},
        json={
            "snippet": {
                "playlistId": playlist_id,
                "resourceId": {"kind": "youtube#video", "videoId": video_id},
            }
        },
    )
    return _id_of(response)

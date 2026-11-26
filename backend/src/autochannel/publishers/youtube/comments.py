"""Comentários do YouTube (F3-T07a e F3-T07b): ler `commentThreads` e enviar `comments.insert`.

Custo em cota: `commentThreads.list` = 1 unidade por página; `comments.insert` = 50 (QuotaRule).
A cota é reservada pelo job antes de cada chamada, pelo gancho `before_page`. Funções puras
(`parse_threads`) são testadas sem rede; o resto roda com um `httpx.AsyncClient` injetado.

`text` vem com `textFormat=plainText` e é guardado como texto puro: nunca como HTML.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

from autochannel.jobs.errors import RetryableError
from autochannel.publishers.youtube.upload import UploadAuth, raise_for_status

COMMENT_THREADS_URL = "https://www.googleapis.com/youtube/v3/commentThreads"
COMMENTS_URL = "https://www.googleapis.com/youtube/v3/comments"
PAGE_SIZE = 100
# Page cap per video and sweep (F3-T07a, 0f1feb1): protects the upload quota, 300 comments max.
MAX_PAGES = 3
MAX_REPLY_PAGES = 5  # anti-duplicate lookup: up to 500 replies under one comment
REQUEST_TIMEOUT = httpx.Timeout(60.0, connect=30.0)

BeforePage = Callable[[], Awaitable[None]]


class CommentsDisabledError(Exception):
    """O vídeo tem os comentários desligados (`commentsDisabled`). Não é falha da varredura."""


@dataclass(frozen=True)
class CommentRecord:
    external_id: str
    parent_external_id: str | None
    author_name: str
    author_external_id: str
    text: str
    like_count: int
    published_at: datetime


def parse_comment(item: dict[str, Any], parent_external_id: str | None = None) -> CommentRecord:
    snippet = item["snippet"]
    author = snippet.get("authorChannelId") or {}
    return CommentRecord(
        external_id=str(item["id"]),
        parent_external_id=parent_external_id,
        author_name=str(snippet.get("authorDisplayName", ""))[:200],
        author_external_id=str(author.get("value", "")),
        # `textDisplay` (plainText): `textOriginal` só volta para o autor do comentário.
        text=str(snippet.get("textDisplay", "")),
        like_count=int(snippet.get("likeCount", 0)),
        published_at=datetime.fromisoformat(str(snippet["publishedAt"])),
    )


def parse_threads(payload: dict[str, Any]) -> list[CommentRecord]:
    """Um `commentThread` traz o comentário de topo e, no máximo, algumas respostas."""
    records: list[CommentRecord] = []
    for thread in payload.get("items", []):
        top = thread["snippet"]["topLevelComment"]
        top_record = parse_comment(top)
        records.append(top_record)
        for reply in (thread.get("replies") or {}).get("comments", []):
            records.append(parse_comment(reply, parent_external_id=top_record.external_id))
    return records


def _reason(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["errors"][0]["reason"])
    except (ValueError, KeyError, IndexError, TypeError):
        return str(response.status_code)


async def send_authorized(
    client: httpx.AsyncClient,
    auth: UploadAuth,
    method: str,
    url: str,
    *,
    params: dict[str, str] | None = None,
    json: Any = None,
) -> httpx.Response:
    """Envia com o token atual; um 401 renova o token uma vez e repete."""

    async def once() -> httpx.Response:
        try:
            return await client.request(
                method,
                url,
                params=params,
                json=json,
                headers={"Authorization": f"Bearer {auth.token}"},
            )
        except httpx.TransportError as error:
            raise RetryableError("youtube.network", str(error)) from error

    response = await once()
    if response.status_code == 401:
        await auth.refresh()
        response = await once()
    return response


async def fetch_new_comments(
    client: httpx.AsyncClient,
    auth: UploadAuth,
    video_id: str,
    known_ids: set[str],
    *,
    before_page: BeforePage,
) -> list[CommentRecord]:
    """Comentários novos de um vídeo, do mais recente para trás, até achar um já conhecido.

    `order=time` devolve os mais recentes primeiro: ao encontrar um comentário de topo já
    gravado, tudo o que vem depois também já está, e a varredura para. Respostas conhecidas
    são só puladas. Levanta `CommentsDisabledError` quando o vídeo não aceita comentários.
    """
    new: list[CommentRecord] = []
    page_token: str | None = None
    for _page in range(MAX_PAGES):
        await before_page()
        params = {
            "part": "snippet,replies",
            "videoId": video_id,
            "order": "time",
            "maxResults": str(PAGE_SIZE),
            "textFormat": "plainText",
        }
        if page_token:
            params["pageToken"] = page_token
        response = await send_authorized(client, auth, "GET", COMMENT_THREADS_URL, params=params)
        if response.status_code == 403 and _reason(response) == "commentsDisabled":
            raise CommentsDisabledError("o vídeo tem os comentários desligados")
        if response.status_code != 200:
            raise_for_status(response)
        payload = response.json()
        for record in parse_threads(payload):
            if record.external_id in known_ids:
                if record.parent_external_id is None:
                    return new
                continue
            new.append(record)
        page_token = payload.get("nextPageToken")
        if not page_token:
            break
    return new


async def insert_reply(
    client: httpx.AsyncClient, auth: UploadAuth, parent_id: str, text: str
) -> str:
    """Publica a resposta (`comments.insert`, 50 unidades) e devolve o id do comentário criado."""
    response = await send_authorized(
        client,
        auth,
        "POST",
        COMMENTS_URL,
        params={"part": "snippet"},
        json={"snippet": {"parentId": parent_id, "textOriginal": text}},
    )
    if response.status_code not in (200, 201):
        raise_for_status(response)
    return str(response.json()["id"])


def _same_text(left: str, right: str) -> bool:
    return " ".join(left.split()) == " ".join(right.split())


async def find_own_reply(
    client: httpx.AsyncClient,
    auth: UploadAuth,
    parent_id: str,
    own_channel_id: str,
    text: str,
    *,
    before_next_page: BeforePage | None = None,
) -> str | None:
    """Id da resposta do PRÓPRIO canal com este texto sob `parent_id`, se já existir.

    Evita resposta duplicada quando o `comments.insert` deu certo mas a resposta HTTP se perdeu.
    Pagina com `pageToken` (até `MAX_REPLY_PAGES` páginas de 100). A cota da 1ª página é do
    chamador; `before_next_page` é chamado antes de cada página seguinte (1 unidade cada).
    """
    page_token: str | None = None
    for page in range(MAX_REPLY_PAGES):
        if page > 0 and before_next_page is not None:
            await before_next_page()
        params = {
            "part": "snippet",
            "parentId": parent_id,
            "maxResults": str(PAGE_SIZE),
            "textFormat": "plainText",
        }
        if page_token:
            params["pageToken"] = page_token
        response = await send_authorized(client, auth, "GET", COMMENTS_URL, params=params)
        if response.status_code != 200:
            raise_for_status(response)
        payload = response.json()
        for item in payload.get("items", []):
            snippet = item.get("snippet") or {}
            author = (snippet.get("authorChannelId") or {}).get("value", "")
            shown = str(snippet.get("textOriginal") or snippet.get("textDisplay") or "")
            if own_channel_id and author == own_channel_id and _same_text(shown, text):
                return str(item["id"])
        page_token = payload.get("nextPageToken")
        if not page_token:
            break
    return None

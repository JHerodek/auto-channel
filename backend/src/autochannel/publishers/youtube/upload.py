"""Upload retomável do YouTube Data API v3 (F1-T24a, passos 3 e 4).

Protocolo: `POST` inicia a sessão e devolve a URI em `Location`; `PUT` envia partes com
`Content-Range`; `308` significa "continue" (com `Range` do que o servidor já tem); `200/201`
significa concluído e traz o `id` do vídeo. Após queda, `PUT … bytes */total` pergunta até onde
o servidor recebeu. Sessão expirada (404/410) recomeça do zero.

Funções puras (`plan_chunks`, `metadata_body`, `parse_next_offset`) são testadas sem rede; o
resto roda com um `httpx.AsyncClient` injetado, testado com `httpx.MockTransport`.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import PublicationInput
from autochannel.publishers.errors import AuthRejectedError, QuotaExceededError

PLATFORM = "youtube"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos"
THUMBNAIL_URL = "https://www.googleapis.com/upload/youtube/v3/thumbnails/set"
CHUNK_BYTES = 8 * 1024 * 1024
ALIGNMENT_BYTES = 256 * 1024  # o YouTube exige partes múltiplas de 256 KiB, exceto a última
MAX_THUMBNAIL_BYTES = 2 * 1024 * 1024
MAX_RESUMES = 5
REQUEST_TIMEOUT = httpx.Timeout(300.0, connect=30.0)

Pair = tuple[int, int]  # início e fim (inclusivo) de uma parte


class ThumbnailError(Exception):
    """A thumbnail não foi aceita. Não invalida o vídeo já enviado."""


class SessionExpiredError(Exception):
    """A URI da sessão venceu: é preciso iniciar um upload novo."""


def plan_chunks(total: int, chunk: int = CHUNK_BYTES) -> list[Pair]:
    """Partes do arquivo, com fim inclusivo. Todas (menos a última) são múltiplas de 256 KiB."""
    if total <= 0:
        raise ValueError("o arquivo está vazio")
    if chunk % ALIGNMENT_BYTES != 0:
        raise ValueError("a parte precisa ser múltipla de 256 KiB")
    return [(start, min(start + chunk, total) - 1) for start in range(0, total, chunk)]


def parse_next_offset(range_header: str | None, default: int) -> int:
    """`bytes=0-N` no cabeçalho `Range` significa que o servidor tem N+1 bytes."""
    if not range_header:
        return default
    _, _, span = range_header.partition("=")
    _, _, last = span.partition("-")
    return int(last) + 1 if last.strip().isdigit() else default


def metadata_body(pub: PublicationInput) -> dict[str, Any]:
    status: dict[str, Any] = {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": pub.made_for_kids,
        "containsSyntheticMedia": pub.synthetic_content,
    }
    if pub.publish_at is not None:
        # `publishAt` só vale com `private`; o horário sai em UTC com sufixo Z.
        status["publishAt"] = pub.publish_at.strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "snippet": {
            "title": pub.title,
            "description": pub.description,
            "tags": pub.tags,
            "categoryId": pub.category_id,
            "defaultLanguage": pub.language,
        },
        "status": status,
    }


def _reason(response: httpx.Response) -> str:
    try:
        errors = response.json()["error"]["errors"]
        return str(errors[0]["reason"])
    except (ValueError, KeyError, IndexError, TypeError):
        return str(response.status_code)


def raise_for_status(response: httpx.Response) -> None:
    """Traduz a resposta de erro para a exceção que o job entende."""
    code = response.status_code
    if code == 403 and _reason(response) == "quotaExceeded":
        raise QuotaExceededError(PLATFORM, "cota diária do YouTube esgotada")
    if code == 403 and _reason(response) == "uploadLimitExceeded":
        raise PermanentError("youtube.upload_limit", "o YouTube recusou o envio: limite de uploads")
    if code == 401:
        raise AuthRejectedError(PLATFORM, "token recusado")
    if code == 429 or code >= 500:
        raise RetryableError("youtube.unavailable", f"YouTube respondeu {code}")
    raise PermanentError("youtube.rejected", f"YouTube recusou a requisição ({code})")


@dataclass
class UploadAuth:
    token: str
    renew: Callable[[], Awaitable[str]] | None

    async def refresh(self) -> None:
        if self.renew is None:
            raise AuthRejectedError(PLATFORM, "sem como renovar o token")
        self.token = await self.renew()


async def _send(
    client: httpx.AsyncClient,
    auth: UploadAuth,
    method: str,
    url: str,
    *,
    params: dict[str, str] | None = None,
    headers: dict[str, str] | None = None,
    content: bytes | None = None,
    json: Any = None,
) -> httpx.Response:
    """Envia com o token atual; num 401 renova uma vez e repete."""
    for attempt in range(2):
        request_headers = {"Authorization": f"Bearer {auth.token}", **(headers or {})}
        try:
            response = await client.request(
                method,
                url,
                params=params,
                headers=request_headers,
                content=content,
                json=json,
            )
        except httpx.TransportError as error:
            raise RetryableError("youtube.network", str(error)) from error
        if response.status_code != 401 or attempt == 1:
            return response
        await auth.refresh()
    raise AssertionError("unreachable")  # pragma: no cover


async def start_session(
    client: httpx.AsyncClient, auth: UploadAuth, pub: PublicationInput, total: int
) -> str:
    response = await _send(
        client,
        auth,
        "POST",
        UPLOAD_URL,
        params={"uploadType": "resumable", "part": "snippet,status"},
        headers={
            "X-Upload-Content-Type": "video/mp4",
            "X-Upload-Content-Length": str(total),
        },
        json=metadata_body(pub),
    )
    if response.status_code not in (200, 201):
        raise_for_status(response)
    location = response.headers.get("Location")
    if not location:
        raise RetryableError("youtube.no_session", "o YouTube não devolveu a sessão de upload")
    return str(location)


async def query_offset(
    client: httpx.AsyncClient, auth: UploadAuth, session_uri: str, total: int
) -> tuple[str, int | str]:
    """Pergunta ao servidor até onde ele recebeu. Devolve ("done", id) ou ("offset", bytes)."""
    response = await _send(
        client,
        auth,
        "PUT",
        session_uri,
        headers={"Content-Range": f"bytes */{total}", "Content-Length": "0"},
        content=b"",
    )
    return _interpret(response, default_offset=0)


def _interpret(response: httpx.Response, *, default_offset: int) -> tuple[str, int | str]:
    if response.status_code in (200, 201):
        return "done", str(response.json()["id"])
    if response.status_code == 308:
        return "offset", parse_next_offset(response.headers.get("Range"), default_offset)
    if response.status_code in (404, 410):
        raise SessionExpiredError("a sessão de upload expirou")
    raise_for_status(response)
    raise AssertionError("unreachable")  # pragma: no cover


def _read_range(path: Path, start: int, end: int) -> bytes:
    with path.open("rb") as handle:
        handle.seek(start)
        return handle.read(end - start + 1)


SaveState = Callable[[dict[str, Any]], Awaitable[None]]


async def upload_resumable(
    client: httpx.AsyncClient,
    auth: UploadAuth,
    pub: PublicationInput,
    *,
    save_state: SaveState,
    resume_state: dict[str, Any] | None,
) -> str:
    """Envia o vídeo em partes e devolve o `id` do YouTube. Retoma se `resume_state` tiver a URI."""
    total = await asyncio.to_thread(lambda: pub.video_path.stat().st_size)
    state = dict(resume_state or {})
    session_uri = state.get("session_uri")
    if session_uri is None:
        session_uri = await start_session(client, auth, pub, total)
        offset = 0
        await save_state({"session_uri": session_uri, "bytes_sent": 0})
    else:
        try:
            kind, value = await query_offset(client, auth, str(session_uri), total)
        except SessionExpiredError:
            session_uri = await start_session(client, auth, pub, total)
            kind, value = "offset", 0
            await save_state({"session_uri": session_uri, "bytes_sent": 0})
        if kind == "done":
            return str(value)
        offset = int(value)

    resumes = 0
    while offset < total:
        start, end = offset, min(offset + CHUNK_BYTES, total) - 1
        data = await asyncio.to_thread(_read_range, pub.video_path, start, end)
        try:
            response = await _send(
                client,
                auth,
                "PUT",
                str(session_uri),
                headers={
                    "Content-Range": f"bytes {start}-{end}/{total}",
                    "Content-Length": str(len(data)),
                },
                content=data,
            )
        except RetryableError:
            response = None
        if response is not None and response.status_code in (200, 201, 308):
            kind, value = _interpret(response, default_offset=start)
            if kind == "done":
                return str(value)
            offset = int(value)
            await save_state({"session_uri": session_uri, "bytes_sent": offset})
            continue
        # queda de rede, 5xx ou 429: pergunta ao servidor e retoma dali
        resumes += 1
        if resumes > MAX_RESUMES:
            raise RetryableError("youtube.upload_interrupted", "muitas quedas no envio")
        try:
            kind, value = await query_offset(client, auth, str(session_uri), total)
        except SessionExpiredError as error:
            raise RetryableError("youtube.session_expired", str(error)) from error
        if kind == "done":
            return str(value)
        offset = int(value)
        await save_state({"session_uri": session_uri, "bytes_sent": offset})
    raise RetryableError("youtube.no_video_id", "o envio terminou sem o id do vídeo")


async def set_thumbnail(
    client: httpx.AsyncClient, auth: UploadAuth, video_id: str, path: Path
) -> None:
    data = await asyncio.to_thread(path.read_bytes)
    if len(data) > MAX_THUMBNAIL_BYTES:
        raise ThumbnailError("a thumbnail passa de 2 MB")
    response = await _send(
        client,
        auth,
        "POST",
        THUMBNAIL_URL,
        params={"videoId": video_id},
        headers={"Content-Type": "image/jpeg"},
        content=data,
    )
    if response.status_code != 200:
        raise ThumbnailError(f"YouTube recusou a thumbnail: {_reason(response)}")

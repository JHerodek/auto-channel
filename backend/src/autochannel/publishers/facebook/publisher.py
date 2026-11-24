"""Publicador do Facebook (Página), F5-T07 passo 3: upload em fases e agendamento nativo.

Fases do upload de vídeo da Página (SPIKE: confirmar o nome dos campos no spike da Etapa final):
1. `start`: pede a sessão e devolve `video_id`, `upload_session_id`, `start_offset` e `end_offset`;
2. `transfer`: envia cada parte com `start_offset` e recebe o próximo intervalo; o estado é gravado
   a cada parte, então uma queda retoma do último offset confirmado;
3. `finish`: publica ou agenda. Agendar é nativo: `published=false`, `video_state=SCHEDULED` e
   `scheduled_publish_time` em UNIX (UTC), dentro do intervalo aceito pela Meta.
"""

import asyncio
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import (
    Capabilities,
    PublicationInput,
    RemoteStatus,
    UploadContext,
    UploadResult,
)
from autochannel.publishers.facebook.errors import user_message
from autochannel.publishers.instagram.auth import GRAPH_VERSION

GRAPH_VIDEO = f"https://graph-video.facebook.com/{GRAPH_VERSION}"
GRAPH = f"https://graph.facebook.com/{GRAPH_VERSION}"
MIN_DURATION_S = 3
MAX_DURATION_S = 90  # Reels de Página; reconfirmar (SPIKE)
MAX_VIDEO_BYTES = 1024 * 1024 * 1024  # reconfirmar (SPIKE)
MIN_SCHEDULE_AHEAD_S = 10 * 60  # a Meta exige alguns minutos de antecedência
MAX_SCHEDULE_AHEAD_S = 30 * 24 * 3600  # e um limite máximo (SPIKE: confirmar)


class FacebookPublisher:
    platform = "facebook"
    capabilities = Capabilities(
        native_schedule=True,  # a Meta publica no horário pedido
        max_video_bytes=MAX_VIDEO_BYTES,
        max_duration_s=MAX_DURATION_S,
        formats=frozenset({"reel"}),
    )

    def __init__(self, *, clock: Callable[[], datetime] | None = None) -> None:
        self._clock = clock or (lambda: datetime.now(UTC))

    async def validate(self, pub: PublicationInput) -> list[str]:
        problems: list[str] = []
        info = pub.video_info
        if info is None:
            problems.append("video_info_missing")
        else:
            if not MIN_DURATION_S <= info.duration_s <= MAX_DURATION_S:
                problems.append("duration_out_of_range")
            if info.width >= info.height:
                problems.append("aspect_not_vertical")
            if info.size_bytes > MAX_VIDEO_BYTES:
                problems.append("file_too_large")
        if pub.publish_at is not None:
            ahead = (pub.publish_at - self._clock()).total_seconds()
            if not MIN_SCHEDULE_AHEAD_S <= ahead <= MAX_SCHEDULE_AHEAD_S:
                problems.append("schedule_out_of_range")
        return problems

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        if pub.video_info is None:
            raise PermanentError("facebook.no_video_info", "não foi possível ler o vídeo")
        size = pub.video_info.size_bytes
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(300.0, connect=30.0), transport=ctx.transport
        ) as client:
            state = dict(ctx.resume_state or {})
            if not state.get("upload_session_id"):
                state = await _start(client, ctx, pub, size)
            await _transfer(client, ctx, pub, state, size)
            await _finish(client, ctx, pub, state)
        video_id = str(state["video_id"])
        return UploadResult(
            external_id=video_id,
            url=f"https://www.facebook.com/videos/{video_id}",  # SPIKE: formato do link
            quota_units_used=0,  # a cota é por conta (F5-T10)
        )

    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
        async with httpx.AsyncClient(timeout=30.0, transport=ctx.transport) as client:
            body = await _get(client, f"{GRAPH}/{external_id}", ctx, {"fields": "status"})
        video_status = (body.get("status") or {}).get("video_status", "")
        if video_status == "ready":
            return RemoteStatus(state="done")
        if video_status == "error":
            return RemoteStatus(state="failed", detail="o processamento do vídeo falhou")
        return RemoteStatus(state="processing", detail=str(video_status))


async def _start(
    client: httpx.AsyncClient, ctx: UploadContext, pub: PublicationInput, size: int
) -> dict[str, Any]:
    body = await _post(
        client,
        f"{GRAPH_VIDEO}/{pub.external_account_id}/videos",
        ctx,
        {"upload_phase": "start", "file_size": str(size)},
    )
    state = {
        "video_id": str(body["video_id"]),
        "upload_session_id": str(body["upload_session_id"]),
        "offset": int(body.get("start_offset", 0)),
        "end": int(body.get("end_offset", 0)),
    }
    await ctx.save_state(dict(state))
    return state


async def _transfer(
    client: httpx.AsyncClient,
    ctx: UploadContext,
    pub: PublicationInput,
    state: dict[str, Any],
    size: int,
) -> None:
    offset, end = int(state["offset"]), int(state["end"])
    while offset < size:
        chunk = await asyncio.to_thread(_read, pub.video_path, offset, end)
        body = await _post(
            client,
            f"{GRAPH_VIDEO}/{pub.external_account_id}/videos",
            ctx,
            {
                "upload_phase": "transfer",
                "upload_session_id": str(state["upload_session_id"]),
                "start_offset": str(offset),
            },
            files={"video_file_chunk": ("chunk.mp4", chunk, "application/octet-stream")},
        )
        offset, end = int(body["start_offset"]), int(body["end_offset"])
        state.update(offset=offset, end=end)
        await ctx.save_state(dict(state))


async def _finish(
    client: httpx.AsyncClient, ctx: UploadContext, pub: PublicationInput, state: dict[str, Any]
) -> None:
    form = {
        "upload_phase": "finish",
        "upload_session_id": str(state["upload_session_id"]),
        "title": pub.title,
        "description": pub.caption or pub.description,
    }
    if pub.publish_at is not None:
        form.update(
            published="false",
            video_state="SCHEDULED",
            scheduled_publish_time=str(int(pub.publish_at.astimezone(UTC).timestamp())),
        )
    else:
        form.update(published="true")
    await _post(client, f"{GRAPH_VIDEO}/{pub.external_account_id}/videos", ctx, form)


def _read(path: Path, offset: int, end: int) -> bytes:
    with path.open("rb") as source:
        source.seek(offset)
        return source.read(max(end - offset, 0))


async def _post(
    client: httpx.AsyncClient,
    url: str,
    ctx: UploadContext,
    form: dict[str, str],
    files: dict[str, Any] | None = None,
) -> dict[str, Any]:
    try:
        response = await client.post(
            url,
            data=form,
            files=files,
            headers={"Authorization": f"Bearer {ctx.access_token}"},
        )
    except httpx.TransportError as error:
        raise RetryableError("facebook.network", "queda de conexão no envio") from error
    return _body(response)


async def _get(
    client: httpx.AsyncClient, url: str, ctx: UploadContext, params: dict[str, str]
) -> dict[str, Any]:
    try:
        response = await client.get(
            url, params=params, headers={"Authorization": f"Bearer {ctx.access_token}"}
        )
    except httpx.TransportError as error:
        raise RetryableError("facebook.network", "sem conexão com a Meta") from error
    return _body(response)


def _body(response: httpx.Response) -> dict[str, Any]:
    try:
        body: dict[str, Any] = response.json()
    except ValueError:
        body = {}
    if response.status_code >= 500 or response.status_code == 429:
        raise RetryableError("facebook.unavailable", f"Meta indisponível ({response.status_code})")
    if response.status_code >= 400 or "error" in body:
        code = (body.get("error") or {}).get("code")
        message = user_message(body)
        if code in (4, 17, 32, 613):
            raise RetryableError("facebook.rate_limited", message)
        raise PermanentError("facebook.graph_error", message)
    return body

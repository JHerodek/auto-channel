"""Publicador do Facebook (Reel numa Página) com upload em fases e agendamento nativo (F5-T07).

Fluxo (SPIKE: os nomes dos endpoints de Reels e do upload em fases são conferidos na Etapa final):
1. `POST /{page_id}/video_reels` com `upload_phase=start` devolve `video_id` e `upload_url`; o
   estado é gravado antes do envio (retomada);
2. `POST {upload_url}` no host de upload com `Authorization: OAuth <token da Página>`, `offset: 0`
   e `file_size`, com os bytes do arquivo;
3. `POST /{page_id}/video_reels` com `upload_phase=finish`: publica agora (`video_state=PUBLISHED`)
   ou agenda na própria Meta (`video_state=SCHEDULED` + `scheduled_publish_time`, UTC em segundos);
4. `status()` consulta `video_id` até o processamento terminar.

A retomada após falha no meio do envio recomeça do zero (a consulta de progresso é SPIKE). Com os
bytes já enviados (`bytes_sent == tamanho`) o upload é pulado; o marcador `finishing` é gravado
antes do `finish` e, na retomada, o estado do vídeo é consultado antes de repetir (F5-T20).
"""

import asyncio
import dataclasses
import re
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import structlog

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import (
    Capabilities,
    PublicationInput,
    RemoteStatus,
    UploadContext,
    UploadResult,
)
from autochannel.publishers.facebook.auth import GRAPH_HOST, GRAPH_VERSION
from autochannel.publishers.facebook.errors import status_error_message, user_message

logger = structlog.get_logger()

UPLOAD_HOST = "https://rupload.facebook.com"
STREAM_BLOCK_BYTES = 1024 * 1024  # o arquivo vai em blocos de 1 MB, nunca inteiro em memória
_NUMERIC_ID = re.compile(r"^\d{1,32}$")
MIN_DURATION_S = 3
MAX_DURATION_S = 90  # SPIKE: reconfirmar o limite de Reels de Página
MAX_VIDEO_BYTES = 1024 * 1024 * 1024  # SPIKE: reconfirmar
# Agendamento nativo: intervalo permitido pela Meta. SPIKE: reconfirmar os limites.
MIN_SCHEDULE_AHEAD = timedelta(minutes=10)
MAX_SCHEDULE_AHEAD = timedelta(days=75)
# Folga sobre o mínimo da Meta: o relógio dela pode estar adiantado e o envio leva tempo.
SCHEDULE_MARGIN = timedelta(seconds=60)


class FacebookPublisher:
    platform = "facebook"
    capabilities = Capabilities(
        native_schedule=True,  # a própria Meta publica no horário pedido
        max_video_bytes=MAX_VIDEO_BYTES,
        max_duration_s=MAX_DURATION_S,
        formats=frozenset({"reel"}),
        polls_status=True,  # o Reel fica em processamento depois do `finish`
    )

    def __init__(
        self,
        *,
        poll_interval_s: float = 5.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self.poll_interval_s = poll_interval_s
        self.clock = clock  # injetado para o teste de agendamento ser determinístico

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
        # Perto demais não é erro: `_effective_publish_at` sobe para o mínimo da Meta no envio.
        effective = self._effective_publish_at(pub.publish_at)
        if effective is not None and not self._schedule_in_window(effective):
            problems.append("schedule_out_of_range")
        return problems

    def _effective_publish_at(self, when: datetime | None) -> datetime | None:
        """Horário que a Meta aceita: um agendamento mais perto que o mínimo sobe até ele (F5-T18).

        Um job atrasado ou um retry não pode perder o agendamento de vez por ter caído na janela
        de 10 minutos; publicar um pouco depois do pedido é melhor que falhar. Nunca antecipa.
        """
        if when is None or when.tzinfo is None:
            return when  # sem fuso a janela não vale: `_schedule_in_window` recusa
        earliest = self.clock() + MIN_SCHEDULE_AHEAD + SCHEDULE_MARGIN
        return earliest if when < earliest else when

    def _schedule_in_window(self, when: datetime) -> bool:
        if when.tzinfo is None:
            return False  # horário sem fuso não é confiável: a janela só vale em UTC
        now = self.clock()
        return now + MIN_SCHEDULE_AHEAD <= when <= now + MAX_SCHEDULE_AHEAD

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        page_id = pub.external_account_id
        if not page_id:
            raise PermanentError("facebook.page_missing", "a conta não tem a Página escolhida")
        _require_numeric_id(page_id, "facebook.page_id")
        effective = self._effective_publish_at(pub.publish_at)
        if effective is not None and not self._schedule_in_window(effective):
            # Confere antes de subir os bytes: um vídeo enviado e não agendado ficaria órfão.
            raise PermanentError("facebook.schedule_out_of_range", "horário fora do permitido")
        if effective != pub.publish_at:
            pub = dataclasses.replace(pub, publish_at=effective)
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(300.0, connect=30.0),
            transport=ctx.transport,
            follow_redirects=False,  # o Authorization não pode seguir para outro host
        ) as client:
            state = dict(ctx.resume_state or {})
            if state.get("video_id"):
                _require_numeric_id(str(state["video_id"]), "facebook.video_id")
            if not state.get("video_id") or not state.get("upload_url"):
                state = await self._start(client, ctx, page_id)
            video_id = str(state["video_id"])
            # O `finish` pode ter chegado à Meta com a resposta perdida: antes de repetir, confere.
            if state.get("finishing") and await self._is_ready(client, ctx, video_id):
                return _result(video_id)
            if int(state.get("bytes_sent", 0)) != pub.video_path.stat().st_size:
                await self._send_bytes(client, ctx, pub, state)
            state["finishing"] = True
            await ctx.save_state(dict(state))  # marcador antes do `finish`
            await self._finish(client, ctx, page_id, pub, video_id)
        return _result(video_id)

    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
        _require_numeric_id(external_id, "facebook.video_id")
        async with httpx.AsyncClient(
            timeout=30.0, transport=ctx.transport, follow_redirects=False
        ) as client:
            body = await _graph_get(
                client,
                f"{GRAPH_HOST}/{GRAPH_VERSION}/{external_id}",
                ctx,
                {"fields": "status"},
            )
        video_status = _video_status(body)
        if video_status == "ready":
            return RemoteStatus(state="done")
        if video_status == "error":
            return RemoteStatus(state="failed", detail=status_error_message(body))
        return RemoteStatus(state="processing", detail=video_status)

    async def _start(
        self, client: httpx.AsyncClient, ctx: UploadContext, page_id: str
    ) -> dict[str, Any]:
        body = await _graph_post(
            client,
            f"{GRAPH_HOST}/{GRAPH_VERSION}/{page_id}/video_reels",
            ctx,
            {"upload_phase": "start"},
        )
        video_id, upload_url = body.get("video_id"), body.get("upload_url")
        if (
            isinstance(video_id, bool)
            or not isinstance(video_id, str | int)
            or not isinstance(upload_url, str)
            or not upload_url
        ):
            raise PermanentError("facebook.response", "resposta inesperada da Meta")
        _require_numeric_id(str(video_id), "facebook.video_id")
        state = {"video_id": str(video_id), "upload_url": upload_url, "bytes_sent": 0}
        await ctx.save_state(dict(state))  # antes dos bytes: a retomada precisa do id
        return state

    async def _is_ready(self, client: httpx.AsyncClient, ctx: UploadContext, video_id: str) -> bool:
        body = await _graph_get(
            client, f"{GRAPH_HOST}/{GRAPH_VERSION}/{video_id}", ctx, {"fields": "status"}
        )
        return _video_status(body) == "ready"

    async def _send_bytes(
        self,
        client: httpx.AsyncClient,
        ctx: UploadContext,
        pub: PublicationInput,
        state: dict[str, Any],
    ) -> None:
        upload_url = str(state["upload_url"])
        if not upload_url.startswith(f"{UPLOAD_HOST}/"):
            raise PermanentError("facebook.upload_uri", "URI de upload fora da Meta")
        size = pub.video_path.stat().st_size
        if size > MAX_VIDEO_BYTES:
            raise PermanentError("facebook.file_too_large", "o arquivo passa do limite da Meta")
        headers = {
            "Authorization": f"OAuth {ctx.access_token}",
            "offset": "0",
            "file_size": str(size),
            "Content-Length": str(size),
        }
        try:
            response = await client.post(
                upload_url, content=_stream_file(pub.video_path), headers=headers
            )
        except httpx.TransportError as error:
            raise RetryableError("facebook.network", "queda de conexão no envio") from error
        if response.status_code >= 500 or response.status_code == 429:
            raise RetryableError(
                "facebook.unavailable", f"Meta indisponível ({response.status_code})"
            )
        if response.status_code >= 400:
            body = _json(response)
            _log_meta_error(body, response.status_code)
            raise PermanentError("facebook.upload_rejected", user_message(body))
        state["bytes_sent"] = size
        await ctx.save_state(dict(state))

    async def _finish(
        self,
        client: httpx.AsyncClient,
        ctx: UploadContext,
        page_id: str,
        pub: PublicationInput,
        video_id: str,
    ) -> None:
        form: dict[str, str] = {
            "upload_phase": "finish",
            "video_id": video_id,
            "description": pub.caption or pub.title,
            "video_state": "PUBLISHED",
        }
        if pub.publish_at is not None:
            form["video_state"] = "SCHEDULED"
            form["scheduled_publish_time"] = str(int(pub.publish_at.astimezone(UTC).timestamp()))
        await _graph_post(client, f"{GRAPH_HOST}/{GRAPH_VERSION}/{page_id}/video_reels", ctx, form)


def _result(video_id: str) -> UploadResult:
    return UploadResult(
        external_id=video_id,
        url=f"https://www.facebook.com/reel/{video_id}",
        quota_units_used=0,  # a cota é por Página (F5-T10)
    )


async def _stream_file(path: Path) -> AsyncIterator[bytes]:
    """Lê o arquivo em blocos fora do loop de eventos: nunca materializa o vídeo inteiro."""
    source = await asyncio.to_thread(path.open, "rb")
    try:
        while chunk := await asyncio.to_thread(source.read, STREAM_BLOCK_BYTES):
            yield chunk
    finally:
        await asyncio.to_thread(source.close)


def _log_meta_error(body: dict[str, Any], status_code: int) -> None:
    """A mensagem crua da Meta vai só ao log, nunca à tela."""
    error = body.get("error") or {}
    logger.warning(
        "facebook.meta_error",
        http_status=status_code,
        code=error.get("code"),
        message=str(error.get("message", ""))[:300],
    )


def _require_numeric_id(value: str, code: str) -> None:
    """Ids da Graph entram no caminho da URL: só dígitos, para o token não ir a outro endpoint."""
    if not _NUMERIC_ID.fullmatch(value):
        raise PermanentError(code, "identificador da Meta com formato inválido")


def _video_status(body: dict[str, Any]) -> str:
    status = body.get("status")
    if isinstance(status, dict):
        return str(status.get("video_status") or "processing")
    return "processing"


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        body: dict[str, Any] = response.json()
    except ValueError:
        return {}
    return body


async def _graph_get(
    client: httpx.AsyncClient, url: str, ctx: UploadContext, params: dict[str, str]
) -> dict[str, Any]:
    try:
        response = await client.get(
            url, params=params, headers={"Authorization": f"Bearer {ctx.access_token}"}
        )
    except httpx.TransportError as error:
        raise RetryableError("facebook.network", "sem conexão com a Meta") from error
    return _graph_body(response)


async def _graph_post(
    client: httpx.AsyncClient, url: str, ctx: UploadContext, form: dict[str, str]
) -> dict[str, Any]:
    try:
        response = await client.post(
            url, data=form, headers={"Authorization": f"Bearer {ctx.access_token}"}
        )
    except httpx.TransportError as error:
        raise RetryableError("facebook.network", "sem conexão com a Meta") from error
    return _graph_body(response)


def _graph_body(response: httpx.Response) -> dict[str, Any]:
    body = _json(response)
    if response.status_code >= 500 or response.status_code == 429:
        raise RetryableError("facebook.unavailable", f"Meta indisponível ({response.status_code})")
    if response.status_code >= 400 or "error" in body:
        _log_meta_error(body, response.status_code)
        message = user_message(body)
        if (body.get("error") or {}).get("code") in (4, 17, 32, 613):
            raise RetryableError("facebook.rate_limited", message)
        raise PermanentError("facebook.graph_error", message)
    return body

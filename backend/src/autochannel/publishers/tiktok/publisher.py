"""Publicador do TikTok (F5-T04): Direct Post com upload em partes (`FILE_UPLOAD`).

Fluxo: (1) `init` com `source_info.source = "FILE_UPLOAD"` devolve `publish_id` e `upload_url`;
(2) o estado é gravado **antes** de enviar; (3) cada parte vai por `PUT` com `Content-Range` e
`Content-Length` do tamanho real; (4) a última parte responde 201; (5) `status` acompanha o
processamento. Sem auditoria do app, o TikTok só aceita `SELF_ONLY`: o publicador envia isso e
devolve o nível no resultado, para o job marcar a publicação como privada.

Regras do Media Transfer Guide, conferidas em 24/11/2026 (ver `chunks.py`). O `upload_url` vale
1 h; 403 = expirado (refaz o init uma vez), 404 = tarefa inexistente, 416 = progresso diferente.
"""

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
from autochannel.publishers.tiktok.chunks import MIN_CHUNK_BYTES, plan_chunks

logger = structlog.get_logger()

PLATFORM = "tiktok"
INIT_ENDPOINT = "https://open.tiktokapis.com/v2/post/publish/video/init/"
STATUS_ENDPOINT = "https://open.tiktokapis.com/v2/post/publish/status/fetch/"
MIME = "video/mp4"
PRIVATE_LEVEL = "SELF_ONLY"  # único nível aceito sem auditoria do app
CHUNK_BYTES = 10 * 1024 * 1024  # dentro de 5 a 64 MB; a última parte absorve o resto
MAX_VIDEO_BYTES = 4 * 1024 * 1024 * 1024  # limite geral citado na documentação (4 GB)
MAX_DURATION_S = 600  # conservador; reconfirmar no console (SPIKE)
MAX_CAPTION_UTF16 = 2200  # título do Direct Post: até 2200 caracteres UTF-16
# Limites de publicação: temporários, a tarefa é tentada de novo (F5-T20). A mensagem crua do
# TikTok vai só ao log; o usuário vê estes textos.
RETRYABLE_CODES = {
    "spam_risk_too_many_posts": "o TikTok limitou as publicações da conta: será tentada de novo",
    "rate_limit_exceeded": "o TikTok limitou as requisições: a publicação será tentada de novo",
}
AUTH_CODES = frozenset(
    {"access_token_invalid", "scope_not_authorized", "token_not_authorized_for_specific_endpoint"}
)


class _UploadUrlExpiredError(Exception):
    """`upload_url` vencido (403): pede um init novo, uma única vez."""


def utf16_length(text: str) -> int:
    return len(text.encode("utf-16-le")) // 2


class TikTokPublisher:
    platform = PLATFORM
    capabilities = Capabilities(
        native_schedule=False,  # o agendamento é do app (ARQUITETURA §5.5)
        max_video_bytes=MAX_VIDEO_BYTES,
        max_duration_s=MAX_DURATION_S,
        formats=frozenset({"short"}),
        polls_status=True,  # o TikTok processa depois do envio dos bytes
    )

    async def validate(self, pub: PublicationInput) -> list[str]:
        problems: list[str] = []
        info = pub.video_info
        if info is None:
            problems.append("video_info_missing")
        else:
            if info.width >= info.height:
                problems.append("aspect_not_vertical")
            if info.size_bytes > MAX_VIDEO_BYTES:
                problems.append("file_too_large")
            if info.duration_s > MAX_DURATION_S:
                problems.append("duration_too_long")
        if utf16_length(pub.caption or pub.title) > MAX_CAPTION_UTF16:
            problems.append("caption_too_long")
        return problems

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        if pub.video_info is None:
            raise PermanentError("tiktok.no_video_info", "não foi possível ler o vídeo")
        size = pub.video_info.size_bytes
        chunk = size if size < MIN_CHUNK_BYTES else CHUNK_BYTES
        try:
            ranges = plan_chunks(size, chunk)
        except ValueError as error:
            logger.warning("tiktok.plan_chunks", reason=str(error), size=size)
            raise PermanentError(
                "tiktok.file_too_large", "o vídeo não cabe no envio em partes do TikTok"
            ) from error
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(300.0, connect=30.0), transport=ctx.transport
        ) as client:
            state = _resumable(ctx.resume_state, size, chunk, ranges)
            for attempt in range(2):
                if state is None:
                    state = await self._init(client, ctx, pub, size, chunk, len(ranges))
                try:
                    return await self._send_parts(client, ctx, pub, state, ranges, size)
                except _UploadUrlExpiredError:
                    if attempt == 1:
                        raise PermanentError(
                            "tiktok.upload_expired", "o envio expirou duas vezes"
                        ) from None
                    state = None
        raise PermanentError("tiktok.upload_expired", "o envio expirou duas vezes")

    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
        async with httpx.AsyncClient(timeout=30.0, transport=ctx.transport) as client:
            body = await _post_json(
                client, STATUS_ENDPOINT, ctx.access_token, {"publish_id": external_id}
            )
        data = body.get("data")
        data = data if isinstance(data, dict) else {}
        status = str(data.get("status", ""))
        if status == "PUBLISH_COMPLETE":
            return RemoteStatus(state="done")
        if status == "FAILED":
            logger.warning("tiktok.publish_failed", fail_reason=str(data.get("fail_reason", "")))
            return RemoteStatus(state="failed", detail="o TikTok não conseguiu publicar o vídeo")
        return RemoteStatus(state="processing", detail=status)

    async def _init(
        self,
        client: httpx.AsyncClient,
        ctx: UploadContext,
        pub: PublicationInput,
        size: int,
        chunk: int,
        total_chunks: int,
    ) -> dict[str, Any]:
        payload = {
            "post_info": {"title": pub.caption or pub.title, "privacy_level": PRIVATE_LEVEL},
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": chunk,
                "total_chunk_count": total_chunks,
            },
        }
        body = await _post_json(client, INIT_ENDPOINT, ctx.access_token, payload)
        data = body.get("data")
        publish_id = data.get("publish_id") if isinstance(data, dict) else None
        upload_url = data.get("upload_url") if isinstance(data, dict) else None
        if not isinstance(publish_id, str) or not publish_id:
            raise PermanentError("tiktok.response", "resposta inesperada do TikTok")
        if not isinstance(upload_url, str) or not upload_url:
            raise PermanentError("tiktok.response", "resposta inesperada do TikTok")
        state = {
            "publish_id": publish_id,
            "upload_url": upload_url,
            "video_size": size,
            "chunk_size": chunk,
            "bytes_sent": 0,
        }
        await ctx.save_state(state)  # antes do primeiro byte: uma queda não perde o publish_id
        return state

    async def _send_parts(
        self,
        client: httpx.AsyncClient,
        ctx: UploadContext,
        pub: PublicationInput,
        state: dict[str, Any],
        ranges: list[tuple[int, int]],
        size: int,
    ) -> UploadResult:
        _check_upload_url(str(state["upload_url"]))
        offset = int(state.get("bytes_sent", 0))
        with pub.video_path.open("rb") as video:
            for start, end in ranges:
                if start < offset:
                    continue
                video.seek(start)
                body = video.read(end - start + 1)
                headers = {
                    "Content-Type": MIME,
                    "Content-Length": str(len(body)),
                    "Content-Range": f"bytes {start}-{end}/{size}",
                }
                response = await _put_part(client, str(state["upload_url"]), headers, body)
                if response.status_code not in (200, 201, 206):
                    _raise_for_part(response, start)
                if end == size - 1:  # a última parte aceita (200, 201 ou 206) fecha o envio
                    return self._result(str(state["publish_id"]))
                state["bytes_sent"] = end + 1
                await ctx.save_state(dict(state))
        raise RetryableError("tiktok.incomplete", "o TikTok não confirmou o fim do envio")

    def _result(self, publish_id: str) -> UploadResult:
        return UploadResult(
            external_id=publish_id,
            url="",  # só existe depois do processamento; o status atualiza
            quota_units_used=0,  # a cota é por conta (F5-T10), não por unidade do YouTube
            privacy=PRIVATE_LEVEL,
        )


def _resumable(
    resume_state: dict[str, Any] | None,
    size: int,
    chunk: int,
    ranges: list[tuple[int, int]],
) -> dict[str, Any] | None:
    """Estado salvo só vale se ainda descreve este envio; senão, novo `init` (sem Range torto)."""
    if not (resume_state and resume_state.get("upload_url") and resume_state.get("publish_id")):
        return None
    if resume_state.get("video_size") != size or resume_state.get("chunk_size") != chunk:
        return None  # o arquivo ou a constante mudaram desde o `init`
    boundaries = {0} | {start for start, _ in ranges} | {end + 1 for _, end in ranges}
    if int(resume_state.get("bytes_sent", 0)) not in boundaries:
        return None  # progresso no meio de uma parte: recomeça do início
    return dict(resume_state)


async def _put_part(
    client: httpx.AsyncClient, url: str, headers: dict[str, str], body: bytes
) -> httpx.Response:
    try:
        return await client.put(url, content=body, headers=headers)
    except httpx.TransportError as error:
        raise RetryableError("tiktok.network", "queda de conexão no envio") from error


def _raise_for_part(response: httpx.Response, start: int) -> None:
    code = response.status_code
    if code == 403:
        raise _UploadUrlExpiredError()
    if code in (400, 404):
        raise PermanentError(
            "tiktok.upload_rejected", f"TikTok recusou a parte em {start} ({code})"
        )
    if code == 416:
        # Progresso fora de sincronia: a sessão de upload não serve mais; refaz o init uma vez.
        raise _UploadUrlExpiredError()
    raise RetryableError("tiktok.unavailable", f"TikTok indisponível no envio ({code})")


async def _post_json(
    client: httpx.AsyncClient, url: str, token: str, payload: dict[str, Any]
) -> dict[str, Any]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json; charset=UTF-8",
    }
    try:
        response = await client.post(url, json=payload, headers=headers)
    except httpx.TransportError as error:
        raise RetryableError("tiktok.network", "sem conexão com o TikTok") from error
    if response.status_code == 429 or response.status_code >= 500:
        raise RetryableError("tiktok.unavailable", f"TikTok indisponível ({response.status_code})")
    try:
        body = response.json()
    except ValueError as error:
        raise PermanentError("tiktok.response", "resposta inesperada do TikTok") from error
    if not isinstance(body, dict):
        raise PermanentError("tiktok.response", "resposta inesperada do TikTok")
    err_info = body.get("error")
    err_info = err_info if isinstance(err_info, dict) else {}
    if response.status_code >= 400 or str(err_info.get("code", "ok")) != "ok":
        code = str(err_info.get("code", response.status_code))
        logger.warning(
            "tiktok.api_error",
            http_status=response.status_code,
            code=code,
            message=str(err_info.get("message", ""))[:300],
        )
        if code in RETRYABLE_CODES:
            raise RetryableError(f"tiktok.{code}", RETRYABLE_CODES[code])
        if code in AUTH_CODES:
            raise PermanentError(
                f"tiktok.{code}", "o TikTok recusou a autorização: reconecte a conta"
            )
        raise PermanentError(f"tiktok.{code}", "o TikTok recusou o pedido")
    return body


def _check_upload_url(url: str) -> None:
    """O upload_url vem da API ou do banco: só https em host do TikTok."""
    parts = httpx.URL(url)
    if parts.scheme != "https" or not (parts.host or "").endswith(".tiktokapis.com"):
        raise PermanentError("tiktok.upload_url", "endereço de upload fora do TikTok")

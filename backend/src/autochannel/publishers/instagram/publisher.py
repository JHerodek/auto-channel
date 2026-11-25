"""Publicador do Instagram Reels (F5-T05 passo 3): contêiner, upload resumable e publicação.

Fluxo (documentação de Content Publishing, a reconfirmar no spike):
1. `POST /{ig_user_id}/media` com `media_type=REELS` e `upload_type=resumable` devolve o id do
   contêiner e a `uri` de upload; o estado é gravado antes do envio (retomada);
2. `POST {uri}` no host de upload com `Authorization: OAuth <token>`, `offset: 0` e `file_size`,
   com os bytes do arquivo (por stream, em blocos);
3. `GET /{container_id}?fields=status_code` até `FINISHED` (ou `ERROR`/`EXPIRED`, que falham);
4. `POST /{ig_user_id}/media_publish` com `creation_id` publica; o `media_id` é gravado.

Retomada (F5-T20): `bytes_sent == tamanho` pula o reenvio; `publishing` evita novo contêiner e nova
publicação; `media_id` encerra a operação sem chamar a Meta. A retomada de um envio interrompido no
meio dos bytes recomeça do zero: a consulta de progresso do upload é SPIKE (F5-T05 passo 3). O
`login_type` é obrigatório: sem ele o adaptador não é criado.
"""

import asyncio
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import structlog

from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import (
    Capabilities,
    PublicationInput,
    RemoteStatus,
    UploadContext,
    UploadResult,
)
from autochannel.publishers.instagram.auth import GRAPH_VERSION, LOGIN_TYPES
from autochannel.publishers.instagram.errors import status_error_message, user_message
from autochannel.publishers.temp_url import PublicUrlSession, TunnelProvider, open_public_url

logger = structlog.get_logger()

GRAPH_HOST = "https://graph.facebook.com"
UPLOAD_HOST = "https://rupload.facebook.com"
MIN_DURATION_S = 3
MAX_DURATION_S = 900  # 15 min; reconfirmar na documentação (SPIKE)
MAX_VIDEO_BYTES = 1024 * 1024 * 1024  # 1 GB; reconfirmar (SPIKE)
MAX_CAPTION_CHARS = 2200
MAX_HASHTAGS = 30
POLL_ATTEMPTS = 60
STREAM_BLOCK_BYTES = 1024 * 1024  # o arquivo vai em blocos de 1 MB, nunca inteiro em memória
_NUMERIC_ID = re.compile(r"^\d{1,32}$")


class InstagramPublisher:
    platform = "instagram"
    capabilities = Capabilities(
        native_schedule=False,  # o agendamento é do app (a Meta não agenda Reels por aqui)
        max_video_bytes=MAX_VIDEO_BYTES,
        max_duration_s=MAX_DURATION_S,
        formats=frozenset({"reel"}),
    )

    def __init__(
        self,
        *,
        login_type: str,
        ig_user_id: str,
        poll_interval_s: float = 5.0,
        tunnel: TunnelProvider | None = None,
        storage_root: Path | None = None,
    ) -> None:
        if login_type not in LOGIN_TYPES:
            # Sem padrão assumido: o tipo vem da conta, decidido no spike (F5-T05 passo 1).
            raise PermanentError("instagram.login_type", "o tipo de login precisa ser informado")
        self.login_type = login_type
        self.ig_user_id = ig_user_id
        self.poll_interval_s = poll_interval_s
        # Fallback (F5-T06): só com um túnel configurado. Sem ele, o envio é sempre resumable.
        self.tunnel = tunnel
        # Raiz do storage do app: a URL pública só serve arquivo de dentro dela (`temp_url`).
        self.storage_root = storage_root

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
        caption = pub.caption or pub.title
        if len(caption) > MAX_CAPTION_CHARS:
            problems.append("caption_too_long")
        if caption.count("#") > MAX_HASHTAGS:
            problems.append("too_many_hashtags")
        return problems

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        _require_numeric_id(self.ig_user_id, "instagram.ig_user_id")
        state = dict(ctx.resume_state or {})
        if state.get("container_id"):
            _require_numeric_id(str(state["container_id"]), "instagram.container_id")
        if state.get("media_id"):
            # Já publicado numa tentativa anterior: devolve o mesmo id, sem chamar a Meta.
            media_id = str(state["media_id"])
            _require_numeric_id(media_id, "instagram.media_id")
        elif self.tunnel is not None:
            media_id = await self._upload_by_public_url(pub, ctx, self.tunnel, state)
        else:
            media_id = await self._upload_resumable(pub, ctx, state)
        return UploadResult(
            external_id=media_id,
            url="",  # o permalink só existe depois da publicação; a UI mostra o id
            quota_units_used=0,  # a cota é por conta (F5-T10)
        )

    async def _upload_resumable(
        self, pub: PublicationInput, ctx: UploadContext, state: dict[str, Any]
    ) -> str:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(300.0, connect=30.0), transport=ctx.transport
        ) as client:
            if not state.get("container_id") or (
                not state.get("publishing") and not state.get("uri")
            ):
                state = await self._create_container(client, ctx, pub)
            container_id = str(state["container_id"])
            # Uma retentativa depois de `media_publish` pode achar o contêiner já publicado:
            # nesse caso não publica de novo (a Meta pode tratar a duplicata como spam).
            if state.get("publishing") and await self._is_published(client, ctx, container_id):
                return container_id  # TODO(F5-T26): o media id não é conhecido neste caso
            if int(state.get("bytes_sent", 0)) != pub.video_path.stat().st_size:
                await self._upload_bytes(client, ctx, pub, state)
            await self._wait_finished(client, ctx, container_id)
            state["publishing"] = True
            await ctx.save_state(dict(state))  # marcador antes da publicação
            return await self._publish(client, ctx, state)

    async def _upload_by_public_url(
        self,
        pub: PublicationInput,
        ctx: UploadContext,
        tunnel: TunnelProvider,
        state: dict[str, Any],
    ) -> str:
        """Fallback (F5-T06): o túnel expõe o arquivo, a Meta busca a URL e o túnel fecha no fim.

        O `async with` fecha o servidor e o túnel mesmo quando o envio falha. O estado também é
        gravado aqui: com `publishing`, uma retentativa não abre o túnel nem cria outro contêiner
        (senão o Reel seria duplicado).
        """
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(300.0, connect=30.0), transport=ctx.transport
        ) as client:
            if state.get("publishing") and state.get("container_id"):
                container_id = str(state["container_id"])
                if await self._is_published(client, ctx, container_id):
                    return container_id  # TODO(F5-T26): o media id não é conhecido neste caso
                await self._wait_finished(client, ctx, container_id)
                return await self._publish(client, ctx, state)
            async with self._public_session(pub, tunnel) as url:
                container = await _graph_post(
                    client,
                    f"{GRAPH_HOST}/{GRAPH_VERSION}/{self.ig_user_id}/media",
                    ctx,
                    {
                        "media_type": "REELS",
                        "video_url": url,
                        "caption": pub.caption or pub.title,
                        "share_to_feed": "true",
                    },
                )
                container_id = _id_field(container, "id", "instagram.container_id")
                state = {"container_id": container_id}
                await ctx.save_state(dict(state))
                await self._wait_finished(client, ctx, container_id)
                state["publishing"] = True
                await ctx.save_state(dict(state))
                return await self._publish(client, ctx, state)

    def _public_session(self, pub: PublicationInput, tunnel: TunnelProvider) -> PublicUrlSession:
        """Abre a URL pública só para arquivo do storage (a confinação é de `open_public_url`)."""
        root = self.storage_root if self.storage_root is not None else pub.video_path.parent
        try:
            key = pub.video_path.resolve().relative_to(root.resolve()).as_posix()
            return open_public_url(root, key, tunnel)
        except (ValueError, DomainError) as error:
            raise PermanentError(
                "instagram.public_url", "o vídeo não está no armazenamento do app"
            ) from error

    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
        _require_numeric_id(external_id, "instagram.external_id")
        async with httpx.AsyncClient(timeout=30.0, transport=ctx.transport) as client:
            body = await _graph_get(
                client,
                f"{GRAPH_HOST}/{GRAPH_VERSION}/{external_id}",
                ctx,
                {"fields": "status_code"},
            )
        code = str(body.get("status_code", ""))
        if code == "FINISHED":
            return RemoteStatus(state="done")
        if code in ("ERROR", "EXPIRED"):
            return RemoteStatus(state="failed", detail=status_error_message(body))
        return RemoteStatus(state="processing", detail=code)

    async def _create_container(
        self, client: httpx.AsyncClient, ctx: UploadContext, pub: PublicationInput
    ) -> dict[str, Any]:
        form = {
            "media_type": "REELS",
            "upload_type": "resumable",
            "caption": pub.caption or pub.title,
            "share_to_feed": "true",
        }
        body = await _graph_post(
            client, f"{GRAPH_HOST}/{GRAPH_VERSION}/{self.ig_user_id}/media", ctx, form
        )
        uri = body.get("uri")
        if not isinstance(uri, str) or not uri:
            raise PermanentError("instagram.response", "resposta inesperada da Meta")
        state = {
            "container_id": _id_field(body, "id", "instagram.container_id"),
            "uri": uri,
            "bytes_sent": 0,
        }
        await ctx.save_state(dict(state))  # antes dos bytes: a retomada precisa do contêiner
        return state

    async def _upload_bytes(
        self,
        client: httpx.AsyncClient,
        ctx: UploadContext,
        pub: PublicationInput,
        state: dict[str, Any],
    ) -> None:
        if not str(state["uri"]).startswith(f"{UPLOAD_HOST}/"):
            raise PermanentError("instagram.upload_uri", "URI de upload fora da Meta")
        size = pub.video_path.stat().st_size
        headers = {
            "Authorization": f"OAuth {ctx.access_token}",
            "offset": "0",
            "file_size": str(size),
            "Content-Length": str(size),
        }
        try:
            response = await client.post(
                str(state["uri"]), content=_stream_file(pub.video_path), headers=headers
            )
        except httpx.TransportError as error:
            raise RetryableError("instagram.network", "queda de conexão no envio") from error
        if response.status_code >= 500 or response.status_code == 429:
            raise RetryableError(
                "instagram.unavailable", f"Meta indisponível ({response.status_code})"
            )
        if response.status_code >= 400:
            body = _json(response)
            _log_meta_error(body, response.status_code)
            raise PermanentError("instagram.upload_rejected", user_message(body))
        state["bytes_sent"] = size
        await ctx.save_state(dict(state))

    async def _wait_finished(
        self, client: httpx.AsyncClient, ctx: UploadContext, container_id: str
    ) -> None:
        for _ in range(POLL_ATTEMPTS):
            body = await _graph_get(
                client,
                f"{GRAPH_HOST}/{GRAPH_VERSION}/{container_id}",
                ctx,
                {"fields": "status_code,status"},
            )
            code = str(body.get("status_code", ""))
            if code == "FINISHED":
                return
            if code in ("ERROR", "EXPIRED"):
                logger.warning("instagram.processing_failed", detail=str(body.get("status"))[:300])
                raise PermanentError("instagram.processing_failed", status_error_message(body))
            await asyncio.sleep(self.poll_interval_s)
        raise RetryableError("instagram.processing_timeout", "a Meta ainda processa o vídeo")

    async def _is_published(
        self, client: httpx.AsyncClient, ctx: UploadContext, container_id: str
    ) -> bool:
        body = await _graph_get(
            client, f"{GRAPH_HOST}/{GRAPH_VERSION}/{container_id}", ctx, {"fields": "status_code"}
        )
        return str(body.get("status_code", "")) == "PUBLISHED"

    async def _publish(
        self, client: httpx.AsyncClient, ctx: UploadContext, state: dict[str, Any]
    ) -> str:
        body = await _graph_post(
            client,
            f"{GRAPH_HOST}/{GRAPH_VERSION}/{self.ig_user_id}/media_publish",
            ctx,
            {"creation_id": str(state["container_id"])},
        )
        media_id = _id_field(body, "id", "instagram.media_id")
        state["media_id"] = media_id
        await ctx.save_state(dict(state))  # com o id, uma retomada não publica de novo
        return media_id


def _require_numeric_id(value: str, code: str) -> None:
    """Ids da Graph entram no caminho da URL: só dígitos, para o token não ir a outro endpoint."""
    if not _NUMERIC_ID.fullmatch(value):
        raise PermanentError(code, "identificador da Meta com formato inválido")


def _id_field(body: dict[str, Any], key: str, code: str) -> str:
    """Lê um id da resposta: ausente ou de outro tipo é resposta inesperada, não `KeyError`."""
    value = body.get(key)
    if isinstance(value, bool) or not isinstance(value, str | int):
        raise PermanentError("instagram.response", "resposta inesperada da Meta")
    text = str(value)
    _require_numeric_id(text, code)
    return text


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
        "instagram.meta_error",
        http_status=status_code,
        code=error.get("code"),
        message=str(error.get("message", ""))[:300],
    )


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
        raise RetryableError("instagram.network", "sem conexão com a Meta") from error
    return _graph_body(response)


async def _graph_post(
    client: httpx.AsyncClient, url: str, ctx: UploadContext, form: dict[str, str]
) -> dict[str, Any]:
    try:
        response = await client.post(
            url, data=form, headers={"Authorization": f"Bearer {ctx.access_token}"}
        )
    except httpx.TransportError as error:
        raise RetryableError("instagram.network", "sem conexão com a Meta") from error
    return _graph_body(response)


def _graph_body(response: httpx.Response) -> dict[str, Any]:
    body = _json(response)
    if response.status_code >= 500 or response.status_code == 429:
        raise RetryableError("instagram.unavailable", f"Meta indisponível ({response.status_code})")
    if response.status_code >= 400 or "error" in body:
        _log_meta_error(body, response.status_code)
        message = user_message(body)
        if _is_rate_limit(body):
            raise RetryableError("instagram.rate_limited", message)
        raise PermanentError("instagram.graph_error", message)
    return body


def _is_rate_limit(body: dict[str, Any]) -> bool:
    code = (body.get("error") or {}).get("code")
    return code in (4, 17, 32, 613)

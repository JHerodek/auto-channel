"""Publicador do YouTube (F1-T24a): upload retomável, thumbnail e custo em cota.

Recebe o token pronto e uma forma de renová-lo; não toca no banco. O job é quem grava o estado.
"""

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import (
    Capabilities,
    PublicationInput,
    RemoteStatus,
    UploadContext,
    UploadResult,
)
from autochannel.publishers.youtube.upload import (
    PLATFORM,
    ThumbnailError,
    UploadAuth,
    set_thumbnail,
    upload_resumable,
)

VIDEO_INSERT_UNITS = 1600
THUMBNAIL_SET_UNITS = 50
MAX_VIDEO_BYTES = 256 * 1024 * 1024 * 1024  # limite documentado do YouTube (256 GB)
MAX_DURATION_S = 12 * 60 * 60  # 12 h


class YouTubePublisher:
    platform = PLATFORM
    capabilities = Capabilities(
        native_schedule=True,
        max_video_bytes=MAX_VIDEO_BYTES,
        max_duration_s=MAX_DURATION_S,
        formats=frozenset({"long", "short"}),
    )

    async def validate(self, pub: PublicationInput) -> list[str]:
        # Os limites de metadados do YouTube são conferidos no SEO (F1-T21), não aqui.
        return []

    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
        # O YouTube conclui o upload na mesma chamada; o processamento segue sem bloquear.
        return RemoteStatus(state="done")

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
        auth = UploadAuth(token=ctx.access_token, renew=ctx.refresh_access_token)
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(300.0, connect=30.0), transport=ctx.transport
        ) as client:
            video_id = await upload_resumable(
                client,
                auth,
                pub,
                save_state=ctx.save_state,
                resume_state=ctx.resume_state,
            )
            quota = VIDEO_INSERT_UNITS
            thumbnail_error: str | None = None
            if pub.thumbnail_path is not None:
                try:
                    await set_thumbnail(client, auth, video_id, pub.thumbnail_path)
                    quota += THUMBNAIL_SET_UNITS
                except (ThumbnailError, RetryableError, PermanentError) as error:
                    # Falha na thumbnail (inclusive de rede ou de token) não invalida o vídeo
                    # já enviado: o job registra e segue, sem perder o id do vídeo.
                    thumbnail_error = str(error)
        return UploadResult(
            external_id=video_id,
            url=f"https://youtu.be/{video_id}",
            quota_units_used=quota,
            thumbnail_error=thumbnail_error,
        )

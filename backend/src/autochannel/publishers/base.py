"""Porta `Publisher`: envia uma produção a uma plataforma (ARQUITETURA §5.5).

F5-T01 generaliza a porta para todas as redes. `UploadContext` leva o que a publicação precisa
do banco (token, estado de retomada) sem expor sessão ou cofre ao adaptador. `validate` roda
antes de gastar cota ou rede; `status` acompanha o processamento remoto (TikTok, Instagram).
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import httpx


@dataclass(frozen=True)
class Capabilities:
    native_schedule: bool  # a própria plataforma publica no horário (YouTube, Facebook)
    max_video_bytes: int
    max_duration_s: int
    formats: frozenset[str]  # {"long", "short", "reel", "post"}
    needs_public_url_fallback: bool = False
    # O envio termina antes de a rede processar o vídeo: o job `publish.poll` acompanha (F5-T15).
    polls_status: bool = False


@dataclass(frozen=True)
class VideoInfo:
    """Metadados do arquivo, medidos antes da validação (sem rede)."""

    size_bytes: int
    duration_s: float
    width: int
    height: int

    @property
    def is_vertical(self) -> bool:
        return self.height > self.width


@dataclass(frozen=True)
class PublicationInput:
    video_path: Path
    title: str
    description: str
    tags: list[str]
    thumbnail_path: Path | None = None
    category_id: str = "22"
    language: str = "pt-BR"
    made_for_kids: bool = False
    synthetic_content: bool = True
    publish_at: datetime | None = None  # só vale com privacidade `private`, em UTC e no futuro
    caption: str = ""  # legenda das redes sem título (TikTok, Instagram, Facebook, X)
    video_info: VideoInfo | None = None
    external_account_id: str = ""  # id da conta na rede (página, canal, usuário)
    # Raiz do armazenamento do app: quem serve o arquivo por URL pública só serve o que está nela.
    storage_root: Path | None = None


@dataclass
class UploadContext:
    access_token: str = field(repr=False)  # nunca aparece em log ou repr
    save_state: Callable[[dict[str, Any]], Awaitable[None]]
    resume_state: dict[str, Any] | None = None
    refresh_access_token: Callable[[], Awaitable[str]] | None = None
    transport: httpx.AsyncBaseTransport | None = None
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class UploadResult:
    external_id: str
    url: str
    quota_units_used: int
    thumbnail_error: str | None = None
    privacy: str | None = None  # nível efetivo no envio; SELF_ONLY = privado até a auditoria


@dataclass(frozen=True)
class RemoteStatus:
    """Estado do processamento remoto. `state`: processing | done | failed."""

    state: str
    detail: str = ""
    url: str = ""  # link público, quando a rede o devolve ao concluir


class Publisher(Protocol):
    platform: str
    capabilities: Capabilities

    async def validate(self, pub: PublicationInput) -> list[str]: ...  # problemas, sem rede

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult: ...

    async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus: ...

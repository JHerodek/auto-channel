"""Porta `Publisher`: envia uma produção a uma plataforma (ARQUITETURA §5.5).

A F5-T01 generaliza esta porta para as outras redes; aqui só o necessário para o YouTube.
`UploadContext` leva o que a publicação precisa do banco (token, estado de retomada) sem
expor sessão ou cofre ao adaptador.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import httpx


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


@dataclass
class UploadContext:
    access_token: str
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


class Publisher(Protocol):
    platform: str

    async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult: ...

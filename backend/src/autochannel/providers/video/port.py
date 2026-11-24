"""Porta `VideoGenProvider` (F3-T22): geração de vídeo é operação longa (submete e consulta)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Protocol

from autochannel.jobs.errors import PermanentError


class ContentBlockedError(PermanentError):
    """Filtro de segurança do provedor recusou o prompt. Permanente: a cena sugere stock."""

    def __init__(self, message: str = "conteúdo bloqueado pelo provedor") -> None:
        super().__init__("video_gen.blocked", message)


@dataclass(frozen=True)
class VideoGenRequest:
    prompt: str
    duration_s: float
    width: int
    height: int
    seed: int | None = None


@dataclass(frozen=True)
class VideoGenHandle:
    provider: str
    operation_id: str  # id opaco do provedor; fica gravado no job para retomar


@dataclass(frozen=True)
class VideoGenStatus:
    state: Literal["pending", "running", "succeeded", "failed", "cancelled"]
    progress: float | None = None
    error: str | None = None


class VideoGenProvider(Protocol):
    name: str

    def estimate_cost_usd(self, req: VideoGenRequest) -> float: ...

    async def submit(self, req: VideoGenRequest) -> VideoGenHandle: ...

    async def poll(self, handle: VideoGenHandle) -> VideoGenStatus: ...

    async def download(self, handle: VideoGenHandle, dest: Path) -> Path: ...

    async def cancel(self, handle: VideoGenHandle) -> None: ...

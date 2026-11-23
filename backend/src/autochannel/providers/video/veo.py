"""Adaptador Veo (F3-T23): geração de vídeo do Google via `google-genai` (operação longa).

Confirmado no Context7 (python-genai): `client.models.generate_videos(model, prompt, config)`
devolve uma operação; `client.operations.get(operation)` consulta até `done`; o vídeo fica em
`operation.response.generated_videos[0].video`. Nenhum teste toca a rede: o cliente é injetado.
Custo: segundos efetivos do clipe  x  preço por segundo (editável nas Configurações).
"""

import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autochannel.jobs.errors import PermanentError
from autochannel.providers.llm.errors import (
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.video.port import (
    ContentBlockedError,
    VideoGenHandle,
    VideoGenRequest,
    VideoGenStatus,
)

ClientFactory = Callable[[str], Any]
NAME = "veo"


@dataclass(frozen=True)
class VeoConfig:
    model: str
    clip_seconds: int
    price_per_second_usd: float
    aspect: str = "16:9"
    max_seconds_per_production: int = 10


def effective_seconds(req: VideoGenRequest, cfg: VeoConfig) -> int:
    """O clipe do Veo é curto; a cena repete o que falta (F1-T17a)."""
    return min(round(req.duration_s), cfg.clip_seconds)


def estimate_cost(req: VideoGenRequest, cfg: VeoConfig) -> float:
    return round(effective_seconds(req, cfg) * cfg.price_per_second_usd, 4)


def check_production_limit(already_generated_s: int, new_s: int, cfg: VeoConfig) -> None:
    """Limite de segundos por produção: soma dos gerados mais o novo não pode passar."""
    if already_generated_s + new_s > cfg.max_seconds_per_production:
        raise PermanentError(
            "video_gen.production_limit",
            f"limite de {cfg.max_seconds_per_production} s de vídeo por IA nesta produção",
        )


class VeoProvider:
    name = NAME

    def __init__(
        self, api_key: str, cfg: VeoConfig, *, client_factory: ClientFactory | None = None
    ) -> None:
        from google import genai  # importado aqui: o módulo de testes não precisa da rede

        self.cfg = cfg
        factory = client_factory or (lambda key: genai.Client(api_key=key))
        self._client = factory(api_key)

    def estimate_cost_usd(self, req: VideoGenRequest) -> float:
        return estimate_cost(req, self.cfg)

    async def submit(self, req: VideoGenRequest) -> VideoGenHandle:
        from google.genai import types

        operation = await self._call(
            self._client.models.generate_videos,
            model=self.cfg.model,
            prompt=req.prompt,
            config=types.GenerateVideosConfig(
                number_of_videos=1,
                duration_seconds=effective_seconds(req, self.cfg),
                aspect_ratio=self.cfg.aspect,
            ),
        )
        return VideoGenHandle(provider=NAME, operation_id=str(operation.name))

    async def poll(self, handle: VideoGenHandle) -> VideoGenStatus:
        operation = await self._fetch(handle)
        error = getattr(operation, "error", None)
        if error:
            message = str(error.get("message", "") if isinstance(error, dict) else error)
            if "safety" in message.lower() or "filter" in message.lower():
                raise ContentBlockedError(message)
            return VideoGenStatus(state="failed", error=message)
        if getattr(operation, "done", False):
            return VideoGenStatus(state="succeeded", progress=1.0)
        return VideoGenStatus(state="running")

    async def download(self, handle: VideoGenHandle, dest: Path) -> Path:
        operation = await self._fetch(handle)
        video = operation.response.generated_videos[0].video
        data = await self._call(self._client.files.download, file=video)
        await asyncio.to_thread(_write, dest, bytes(data))
        return dest

    async def cancel(self, handle: VideoGenHandle) -> None:
        # A API do Veo não oferece cancelamento: o resultado é descartado ao baixar.
        return None

    async def _fetch(self, handle: VideoGenHandle) -> Any:
        from google.genai import types

        operation = types.GenerateVideosOperation.model_validate({"name": handle.operation_id})
        return await self._call(self._client.operations.get, operation=operation)

    async def _call(self, fn: Callable[..., Any], **kwargs: Any) -> Any:
        try:
            return await asyncio.to_thread(fn, **kwargs)
        except Exception as error:
            raise _map_error(error) from error


def _map_error(error: Exception) -> Exception:
    code = getattr(error, "code", None)
    if code == 429:
        return RateLimitedError(None)
    if code in (401, 403):
        return ProviderAuthError(str(code))
    if isinstance(code, int) and code >= 500:
        return ProviderUnavailableError(str(code))
    return error


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

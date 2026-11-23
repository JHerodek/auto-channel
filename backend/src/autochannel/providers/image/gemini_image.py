"""Adaptador de imagem por IA do Google (F3-T09), via `google-genai` (`models.generate_images`).

Desligado por padrão (`ai.image_enabled=False`). O nome do modelo é configuração: o modelo
atual e o preço por imagem são confirmados pelo usuário na Etapa final (conta paga).
Antes de cada chamada paga, `before_call(custo)` roda: é ali que o orçamento (F0-T20) freia.
"""

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from decimal import Decimal
from pathlib import Path
from typing import Any

from google import genai
from google.genai import types

from autochannel.providers.image.port import ImageResult

BeforeCall = Callable[[Decimal], Awaitable[None]]
ClientFactory = Callable[[str], Any]


class GeminiImageProvider:
    name = "gemini"

    def __init__(
        self,
        api_key: str,
        model: str,
        *,
        price_usd: Decimal,
        before_call: BeforeCall,
        client_factory: ClientFactory | None = None,
    ) -> None:
        self.model = model
        self.price_usd = price_usd
        self._before_call = before_call
        factory = client_factory or (lambda key: genai.Client(api_key=key))
        self._client = factory(api_key)

    async def generate(self, prompt: str, *, width: int, height: int, out_dir: Path) -> ImageResult:
        await self._before_call(self.price_usd)  # orçamento antes de qualquer chamada paga
        aspect = "16:9" if width >= height else "9:16"
        response = await asyncio.to_thread(
            self._client.models.generate_images,
            model=self.model,
            prompt=prompt,
            config=types.GenerateImagesConfig(number_of_images=1, aspect_ratio=aspect),
        )
        image_bytes = response.generated_images[0].image.image_bytes
        path = out_dir / f"gemini-{uuid.uuid4().hex}.png"
        await asyncio.to_thread(_write, path, image_bytes)
        return ImageResult(
            path=path, width=width, height=height, provider="gemini", model=self.model
        )


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

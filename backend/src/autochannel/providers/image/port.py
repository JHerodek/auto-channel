"""Porta `ImageGenProvider`: gera uma imagem a partir de um prompt (cena `ai_image`)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class ImageResult:
    path: Path
    width: int
    height: int
    provider: str
    model: str


class ImageGenProvider(Protocol):
    name: str

    async def generate(
        self, prompt: str, *, width: int, height: int, out_dir: Path
    ) -> ImageResult: ...

"""Fake de geração de imagem: desenha com Pillow um fundo liso com o prompt escrito."""

import asyncio
import uuid
from pathlib import Path

from PIL import Image, ImageDraw

from autochannel.providers.image.port import ImageResult

FAKE_COLOR = (32, 64, 96)


class FakeImageGenProvider:
    name = "fake"

    async def generate(self, prompt: str, *, width: int, height: int, out_dir: Path) -> ImageResult:
        path = out_dir / f"fake-{uuid.uuid4().hex}.png"
        await asyncio.to_thread(_draw, prompt, width, height, path)
        return ImageResult(path=path, width=width, height=height, provider="fake", model="fake")


def _draw(prompt: str, width: int, height: int, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    image = Image.new("RGB", (width, height), FAKE_COLOR)
    ImageDraw.Draw(image).text((24, 24), prompt[:200], fill=(255, 255, 255))
    image.save(path, format="PNG")

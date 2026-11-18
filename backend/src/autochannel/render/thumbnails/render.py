"""Renderização das miniaturas: 3 layouts fixos sobre o quadro base (F1-T20, passo 4).

Saída JPEG 1280x720. Determinística: a mesma entrada gera o mesmo sha256. Se passar de 2 MB
(limite do YouTube), a qualidade cai em passos de 4 até caber.
"""

import io
import re
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageEnhance

from autochannel.domain.errors import DomainError
from autochannel.render.thumbnails.text import DEFAULT_FONT, LINE_SPACING, STROKE, fit_text

WIDTH, HEIGHT = 1280, 720
MAX_BYTES = 2 * 1024 * 1024
START_QUALITY = 88
MIN_QUALITY = 40
LAYOUTS = ("text_left", "text_bottom", "big_number")
NUMBER = re.compile(r"\d")
LOGO_BOX = 160


def _hex(color: str | None, fallback: str) -> tuple[int, int, int]:
    value = (color or fallback).lstrip("#")
    return int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)


def _base(image: Image.Image) -> Image.Image:
    frame = image.convert("RGB").resize((WIDTH, HEIGHT), Image.Resampling.LANCZOS)
    return ImageEnhance.Brightness(frame).enhance(0.65)  # escurecido 35%


def _outlined(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: Any,
    fill: tuple[int, int, int],
    align: str = "left",
) -> None:
    draw.multiline_text(
        xy,
        text,
        font=font,
        fill=fill,
        align=align,
        stroke_width=STROKE,
        stroke_fill=(0, 0, 0),
        spacing=LINE_SPACING,
    )


def _gradient_left(canvas: Image.Image) -> None:
    shade = Image.new("L", (WIDTH, HEIGHT), 0)
    draw = ImageDraw.Draw(shade)
    for x in range(WIDTH // 2):
        draw.line([(x, 0), (x, HEIGHT)], fill=int(170 * (1 - x / (WIDTH // 2))))
    canvas.paste(Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0)), (0, 0), shade)


def _layout_text_left(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    text: str,
    colors: dict[str, str],
    font_path: Path,
) -> None:
    _gradient_left(canvas)
    font, lines = fit_text(draw, text, font_path, 640, 600, max_lines=3)
    _outlined(draw, (60, 60), "\n".join(lines), font, _hex(colors.get("text"), "#ffffff"))


def _layout_text_bottom(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    text: str,
    colors: dict[str, str],
    font_path: Path,
) -> None:
    band = Image.new("RGB", (WIDTH, 260), _hex(colors.get("background"), "#181a1e"))
    canvas.paste(band, (0, HEIGHT - 260))
    font, lines = fit_text(draw, text, font_path, WIDTH - 120, 220, max_lines=2)
    _outlined(draw, (60, HEIGHT - 240), "\n".join(lines), font, _hex(colors.get("text"), "#ffffff"))


def _layout_big_number(
    canvas: Image.Image,
    draw: ImageDraw.ImageDraw,
    text: str,
    colors: dict[str, str],
    font_path: Path,
) -> None:
    _gradient_left(canvas)
    words = text.split()
    number = next((w for w in words if NUMBER.search(w)), None)
    if number is None:
        _layout_text_left(canvas, draw, text, colors, font_path)
        return
    accent = _hex(colors.get("primary"), "#6c9bcf")
    big, _ = fit_text(draw, number, font_path, 560, 420, max_lines=1)
    _outlined(draw, (60, 80), number, big, accent)
    rest = " ".join(w for w in words if w != number)
    if rest:
        font, lines = fit_text(draw, rest, font_path, 640, 200, max_lines=2)
        _outlined(draw, (60, 540), "\n".join(lines), font, _hex(colors.get("text"), "#ffffff"))


def _encode(image: Image.Image) -> bytes:
    quality = START_QUALITY
    while True:
        out = io.BytesIO()
        image.save(out, format="JPEG", quality=quality, optimize=True)
        data = out.getvalue()
        if len(data) <= MAX_BYTES:
            return data
        if quality - 4 < MIN_QUALITY:
            raise DomainError(
                code="thumbnail.too_large", title="Miniatura grande demais", status=422
            )
        quality -= 4


def render_thumbnail(
    layout: str,
    text: str,
    base: Image.Image,
    brand: dict[str, Any],
    *,
    logo: Image.Image | None = None,
    font_path: Path = DEFAULT_FONT,
) -> bytes:
    if layout not in LAYOUTS:
        raise DomainError(code="thumbnail.unknown_layout", title="Layout desconhecido", status=422)
    colors: dict[str, str] = brand.get("colors", {})
    canvas = _base(base)
    draw = ImageDraw.Draw(canvas)
    renderers = {
        "text_left": _layout_text_left,
        "text_bottom": _layout_text_bottom,
        "big_number": _layout_big_number,
    }
    renderers[layout](canvas, draw, text, colors, font_path)
    if logo is not None:
        mark = logo.convert("RGBA")
        mark.thumbnail((LOGO_BOX, LOGO_BOX))
        canvas.paste(mark, (WIDTH - mark.width - 40, 40), mark)
    return _encode(canvas)

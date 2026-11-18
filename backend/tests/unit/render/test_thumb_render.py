import hashlib
import io

import pytest
from PIL import Image

from autochannel.render.thumbnails.render import LAYOUTS, MAX_BYTES, render_thumbnail

BRAND = {"colors": {"primary": "#6c9bcf", "text": "#ffffff", "background": "#181a1e"}}
TEXT = "Como dormir melhor todos os dias sem remédio"


def _base() -> Image.Image:
    return Image.linear_gradient("L").convert("RGB").resize((640, 360))


def _size(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size


@pytest.mark.parametrize("layout", LAYOUTS)
def test_each_layout_is_1280_by_720_jpeg_under_the_limit(layout: str) -> None:
    data = render_thumbnail(layout, TEXT, _base(), BRAND)
    assert _size(data) == (1280, 720)
    assert Image.open(io.BytesIO(data)).format == "JPEG"
    assert len(data) <= MAX_BYTES


def test_logo_changes_the_corner_pixel() -> None:
    logo = Image.new("RGBA", (200, 200), (255, 0, 0, 255))
    plain = Image.open(io.BytesIO(render_thumbnail("text_left", TEXT, _base(), BRAND)))
    marked = Image.open(io.BytesIO(render_thumbnail("text_left", TEXT, _base(), BRAND, logo=logo)))
    corner = (1200, 80)
    assert plain.getpixel(corner) != marked.getpixel(corner)


def test_output_is_deterministic() -> None:
    first = render_thumbnail("big_number", "5 hábitos para dormir", _base(), BRAND)
    second = render_thumbnail("big_number", "5 hábitos para dormir", _base(), BRAND)
    assert hashlib.sha256(first).hexdigest() == hashlib.sha256(second).hexdigest()


def test_big_number_without_number_falls_back_to_text_left() -> None:
    data = render_thumbnail("big_number", "Sem número aqui", _base(), BRAND)
    assert _size(data) == (1280, 720)


def test_unknown_layout_is_rejected() -> None:
    from autochannel.domain.errors import DomainError

    with pytest.raises(DomainError):
        render_thumbnail("neon", TEXT, _base(), BRAND)

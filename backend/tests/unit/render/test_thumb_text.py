import pytest
from PIL import Image, ImageDraw

from autochannel.domain.errors import DomainError
from autochannel.render.thumbnails.text import DEFAULT_FONT, MAX_SIZE, fit_text


def _draw() -> ImageDraw.ImageDraw:
    return ImageDraw.Draw(Image.new("RGB", (10, 10)))


def test_short_text_gets_a_large_font() -> None:
    font, lines = fit_text(_draw(), "Sono", DEFAULT_FONT, 600, 300)
    assert lines == ["Sono"]
    assert font.size >= 150
    assert font.size <= MAX_SIZE


def test_long_text_respects_max_lines_and_the_box() -> None:
    text = "Como dormir melhor todos os dias sem remédio"
    draw = _draw()
    font, lines = fit_text(draw, text, DEFAULT_FONT, 600, 300, max_lines=3)
    assert 1 <= len(lines) <= 3
    assert " ".join(lines).split() == text.split()  # quebra só em espaços, sem perder palavras
    left, top, right, bottom = draw.multiline_textbbox((0, 0), "\n".join(lines), font=font)
    assert right - left <= 600
    assert bottom - top <= 300


def test_a_word_bigger_than_the_box_does_not_fit() -> None:
    with pytest.raises(DomainError) as info:
        fit_text(_draw(), "supercalifragilisticoexpialidocio", DEFAULT_FONT, 20, 20)
    assert info.value.code == "thumbnail.text_does_not_fit"


def test_empty_text_is_rejected() -> None:
    with pytest.raises(DomainError):
        fit_text(_draw(), "   ", DEFAULT_FONT, 600, 300)

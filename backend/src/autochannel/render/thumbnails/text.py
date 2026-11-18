"""Texto que cabe na caixa: maior fonte em que as linhas cabem (F1-T20, passo 3)."""

from pathlib import Path

from PIL import ImageDraw, ImageFont

from autochannel.domain.errors import DomainError

FONT_DIR = Path(__file__).resolve().parents[1] / "fonts"
DEFAULT_FONT = FONT_DIR / "Inter-Bold.ttf"
MIN_SIZE = 20
MAX_SIZE = 220
STROKE = 6  # contorno do texto (px); entra na medida da caixa
LINE_SPACING = 8  # espaço extra entre linhas (px)


def _wrap(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont, width: int
) -> list[str] | None:
    """Quebra só em espaços. None se alguma palavra sozinha não cabe na largura."""
    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = f"{current} {word}".strip()
        if _measure(draw, candidate, font) <= width:
            current = candidate
            continue
        if not current:
            return None  # palavra maior que a caixa
        lines.append(current)
        current = word
        if _measure(draw, word, font) > width:
            return None
    if current:
        lines.append(current)
    return lines


def _measure(draw: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> int:
    left, _, right, _ = draw.textbbox((0, 0), text, font=font)
    return int(right - left)


def _fits(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont,
    box_w: int,
    box_h: int,
    max_lines: int,
) -> list[str] | None:
    lines = _wrap(draw, text, font, box_w)
    if lines is None or len(lines) > max_lines:
        return None
    # Medida real do bloco como será desenhado (métrica da fonte, espaçamento e contorno), a
    # partir da âncora (0, 0): o que passa de `box_h` ou `box_w` sairia da caixa.
    _, _, right, bottom = draw.multiline_textbbox(
        (0, 0), "\n".join(lines), font=font, spacing=LINE_SPACING, stroke_width=STROKE
    )
    if bottom > box_h or right > box_w:
        return None
    return lines


def fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font_path: Path,
    box_w: int,
    box_h: int,
    max_lines: int = 3,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Maior fonte (de MIN_SIZE a MAX_SIZE px) em que o texto cabe na caixa, com as linhas."""
    if not text.strip():
        raise DomainError(code="thumbnail.empty_text", title="Texto vazio", status=422)
    best: tuple[ImageFont.FreeTypeFont, list[str]] | None = None
    low, high = MIN_SIZE, MAX_SIZE
    while low <= high:  # o cabimento é monotônico: fonte menor cabe se a maior cabe
        size = (low + high) // 2
        font = ImageFont.truetype(str(font_path), size)
        lines = _fits(draw, text, font, box_w, box_h, max_lines)
        if lines is not None:
            best = (font, lines)
            low = size + 1
        else:
            high = size - 1
    if best is None:
        raise DomainError(
            code="thumbnail.text_does_not_fit",
            title="O texto não cabe na miniatura",
            status=422,
            detail=f"Encurte o texto ou aumente a caixa (mínimo {MIN_SIZE} px).",
        )
    return best

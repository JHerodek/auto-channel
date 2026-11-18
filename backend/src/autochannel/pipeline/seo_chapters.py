"""Capítulos da descrição do YouTube a partir das fronteiras das seções (função pura).

Regras do YouTube: o primeiro capítulo começa em 0:00, são pelo menos 3, e cada um dura 10 s ou
mais. Se não cumprir, não há capítulos (devolve vazio), para não publicar uma lista inválida.
"""

from collections.abc import Sequence

MIN_CHAPTERS = 3
MIN_CHAPTER_SECONDS = 10.0


def format_timestamp(seconds: float) -> str:
    total = int(seconds)
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def build_chapters(sections: Sequence[tuple[float, str]], total_s: float | None = None) -> str:
    """`sections` é a lista (início em segundos, título), em ordem. `total_s` fecha a última."""
    if len(sections) < MIN_CHAPTERS or sections[0][0] != 0:
        return ""
    ends = [start for start, _ in sections[1:]] + ([total_s] if total_s is not None else [])
    for (start, _), end in zip(sections, ends, strict=False):
        if end is not None and end - start < MIN_CHAPTER_SECONDS:
            return ""
    return "\n".join(f"{format_timestamp(start)} {title}" for start, title in sections)

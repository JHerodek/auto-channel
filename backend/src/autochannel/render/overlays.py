"""Textos sobrepostos por segmento (F3-T12, passo 2): tempo local ao clipe, puro.

Um texto que atravessa dois clipes vira uma linha por clipe, cada uma com tempo local ao seu
segmento. Assim a mudança de um texto só altera o hash dos segmentos que ele toca.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from autochannel.render.timeline import TextItem


@dataclass(frozen=True)
class OverlayCue:
    start_s: float
    end_s: float
    text: str
    preset: str


def localize(
    texts: Sequence[TextItem], scene_start_frame: int, scene_frame_count: int, fps: int
) -> list[OverlayCue]:
    """Cortes do texto dentro da cena, convertidos para segundos a partir do início da cena."""
    scene_end = scene_start_frame + scene_frame_count
    cues: list[OverlayCue] = []
    for text in texts:
        start = max(text.start_frame, scene_start_frame)
        end = min(text.start_frame + text.frame_count, scene_end)
        if end <= start:
            continue
        cues.append(
            OverlayCue(
                start_s=(start - scene_start_frame) / fps,
                end_s=(end - scene_start_frame) / fps,
                text=text.text,
                preset=text.preset,
            )
        )
    return cues

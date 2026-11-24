"""Curva de retenção alinhada às cenas (F4-T02b): funções puras, sem banco.

A curva do YouTube vem em razão do tempo: `elapsedVideoTimeRatio` de 0,01 a 1,00. Cada ponto da
lista `curve` é a retenção naquela razão (a lista tem N pontos, o primeiro em 1/N). As fronteiras
das cenas vêm do áudio mestre em segundos; viram razões com `start_s / duration_s`.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Marker:
    scene_id: str
    index: int  # 1-based, para o rótulo "Cena N"
    start_ratio: float


@dataclass(frozen=True)
class SceneDrop:
    scene_id: str
    index: int
    start_ratio: float
    end_ratio: float
    retention_at_start: float
    retention_at_end: float
    drop: float  # queda de retenção dentro da cena (início menos fim)


def scene_markers(boundaries: list[dict[str, object]], duration_s: float) -> list[Marker]:
    """Uma marca por cena, na razão em que a cena começa. Duração zero → sem marcas."""
    if duration_s <= 0:
        return []
    return [
        Marker(
            scene_id=str(item["scene_id"]),
            index=position,
            start_ratio=float(str(item["start_s"])) / duration_s,
        )
        for position, item in enumerate(boundaries, start=1)
    ]


def value_at(curve: list[float], ratio: float) -> float | None:
    """Retenção no ponto mais próximo da razão dada (o ponto `i` cobre a razão `(i+1)/N`)."""
    if not curve:
        return None
    index = round(ratio * len(curve)) - 1
    return curve[min(max(index, 0), len(curve) - 1)]


def drop_per_scene(curve: list[float], markers: list[Marker]) -> list[SceneDrop]:
    """Queda de retenção em cada cena: do início da marca até o início da próxima (ou o fim)."""
    if not curve or not markers:
        return []
    drops: list[SceneDrop] = []
    for position, marker in enumerate(markers):
        end_ratio = markers[position + 1].start_ratio if position + 1 < len(markers) else 1.0
        at_start = value_at(curve, marker.start_ratio)
        at_end = value_at(curve, end_ratio)
        if at_start is None or at_end is None:
            continue
        drops.append(
            SceneDrop(
                scene_id=marker.scene_id,
                index=marker.index,
                start_ratio=marker.start_ratio,
                end_ratio=end_ratio,
                retention_at_start=at_start,
                retention_at_end=at_end,
                drop=round(at_start - at_end, 4),
            )
        )
    return drops

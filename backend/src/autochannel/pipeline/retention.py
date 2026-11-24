"""Alinhamento da curva de retenção com as cenas (F4-T02b): funções puras, sem I/O.

A curva do YouTube vem em razão do tempo (`elapsedVideoTimeRatio`, de 0 a 1) com a retenção
(`audienceWatchRatio`) em cada ponto. As fronteiras das cenas vêm do áudio mestre, em segundos.
Convertemos cada início para razão (`start_s / duration_s`) e medimos a queda dentro de cada cena:
retenção no início da cena menos a retenção no início da cena seguinte (a última termina em 1,0).
"""

import itertools
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Marker:
    scene_id: str
    start_s: float
    start_ratio: float


@dataclass(frozen=True)
class SceneDrop:
    scene_id: str
    start_ratio: float
    retention_at_start: float
    retention_at_end: float
    drop: float


def scene_markers(boundaries: list[dict[str, Any]], duration_s: float) -> list[Marker]:
    """Marcadores de cena na razão do tempo. Duração zero ou negativa não gera marcadores."""
    if duration_s <= 0:
        return []
    markers: list[Marker] = []
    for boundary in boundaries:
        start_s = float(boundary["start_s"])
        ratio = min(max(start_s / duration_s, 0.0), 1.0)
        markers.append(
            Marker(scene_id=str(boundary["scene_id"]), start_s=start_s, start_ratio=ratio)
        )
    return sorted(markers, key=lambda marker: marker.start_ratio)


def retention_at(curve: list[tuple[float, float]], ratio: float) -> float:
    """Retenção na razão `ratio`, por interpolação linear entre os pontos da curva (ordenada)."""
    if ratio <= curve[0][0]:
        return curve[0][1]
    if ratio >= curve[-1][0]:
        return curve[-1][1]
    for (left_ratio, left_value), (right_ratio, right_value) in itertools.pairwise(curve):
        if left_ratio <= ratio <= right_ratio:
            span = right_ratio - left_ratio
            if span <= 0:  # dois pontos na mesma razão: usa o da direita
                return right_value
            weight = (ratio - left_ratio) / span
            return left_value + (right_value - left_value) * weight
    return curve[-1][1]  # não alcançável com a curva ordenada; mantém o último valor


def drop_per_scene(curve: list[tuple[float, float]], markers: list[Marker]) -> list[SceneDrop]:
    """Queda de retenção dentro de cada cena. Curva vazia ou sem marcadores devolve []."""
    if not curve or not markers:
        return []
    points = sorted(curve, key=lambda point: point[0])
    drops: list[SceneDrop] = []
    for index, marker in enumerate(markers):
        end_ratio = markers[index + 1].start_ratio if index + 1 < len(markers) else 1.0
        at_start = retention_at(points, marker.start_ratio)
        at_end = retention_at(points, end_ratio)
        drops.append(
            SceneDrop(
                scene_id=marker.scene_id,
                start_ratio=marker.start_ratio,
                retention_at_start=at_start,
                retention_at_end=at_end,
                drop=at_start - at_end,
            )
        )
    return drops

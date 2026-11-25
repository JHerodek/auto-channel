"""Dividir e aparar o início mantêm a posição na cena (legendas, narração e zoom; ADR-019)."""

from typing import Any

from autochannel.domain.timeline_ops import apply_op
from tests.unit.domain.test_timeline_ops import _doc


def _clip(doc: dict[str, Any], clip_id: str) -> dict[str, Any]:
    return next(c for c in doc["clips"] if c["id"] == clip_id)


def test_split_second_half_continues_the_scene_and_its_zoom() -> None:
    doc, _ = apply_op(_doc(), {"op": "split", "clip": "c2", "at_frame": 150})

    first, second = _clip(doc, "c2"), _clip(doc, "c3")
    assert first.get("scene_offset", 0) == 0
    assert second["scene_offset"] == 48  # não repete as legendas do início da cena
    # o Ken Burns segue a cena inteira, não recomeça o zoom em cada metade
    assert first["zoom_frames"] == second["zoom_frames"] == 111


def test_trim_start_adds_the_delta_to_the_scene_offset() -> None:
    doc, _ = apply_op(_doc(), {"op": "trim", "clip": "c1", "edge": "start", "delta": 12})
    doc, _ = apply_op(doc, {"op": "trim", "clip": "c1", "edge": "start", "delta": 8})

    clip = _clip(doc, "c1")
    assert clip["scene_offset"] == 20
    assert clip["in_frame"] == 20
    assert clip["zoom_frames"] == 102


def test_splitting_a_split_half_keeps_counting_from_the_scene_start() -> None:
    doc, _ = apply_op(_doc(), {"op": "split", "clip": "c1", "at_frame": 40})
    doc, _ = apply_op(doc, {"op": "split", "clip": "c3", "at_frame": 70})

    assert [c.get("scene_offset", 0) for c in doc["clips"][:3]] == [0, 40, 70]

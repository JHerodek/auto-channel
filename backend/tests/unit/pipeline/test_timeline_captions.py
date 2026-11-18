"""Legendas da timeline (F1-T18): tempos por palavra viram cues locais à cena."""

import uuid
from typing import Any

from autochannel.pipeline.timeline import _scene_captions


def _row(word: str, start: float, end: float, scene: uuid.UUID) -> dict[str, Any]:
    return {"w": word, "start": start, "end": end, "scene": str(scene)}


def test_only_words_of_the_scene_become_captions() -> None:
    first, second = uuid.uuid4(), uuid.uuid4()
    rows = [_row("Olá.", 0.0, 0.5, first), _row("Outra.", 0.0, 0.5, second)]

    captions = _scene_captions(rows, first, duration_s=3.0)

    assert [c.text for c in captions] == ["Olá."]


def test_captions_are_clamped_to_the_scene_duration() -> None:
    scene = uuid.uuid4()
    rows = [_row("Fim.", 2.8, 3.4, scene)]

    captions = _scene_captions(rows, scene, duration_s=3.0)

    assert captions[0].start_s == 2.8
    assert captions[0].end_s == 3.0


def test_scene_without_words_has_no_captions() -> None:
    assert _scene_captions([], uuid.uuid4(), duration_s=3.0) == []

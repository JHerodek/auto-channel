"""Validação de clipe em loop (F3-T21): só o clipe marcado como loop passa do fim da fonte."""

import pytest

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import validate_doc


def _doc(*, loop: bool) -> dict[str, object]:
    return {
        "fps": 30,
        "clips": [
            {
                "id": "c1",
                "scene_id": "s1",
                "asset_id": "a1",
                "start_frame": 0,
                "in_frame": 60,
                "frame_count": 180,
                "volume": 1.0,
                "source_frames": 120,
                "loop": loop,
            }
        ],
        "texts": [],
        "transitions": [],
    }


def test_a_looped_clip_may_run_past_its_source() -> None:
    validate_doc(_doc(loop=True))


def test_a_clip_that_is_not_looped_may_not_run_past_its_source() -> None:
    with pytest.raises(DomainError) as error:
        validate_doc(_doc(loop=False))
    assert error.value.code == "timeline.invalid"

"""Validação do documento da timeline (F3-T11a): invariantes e clipes em loop."""

import pytest

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import validate_doc


def _doc(*, in_frame: int, frame_count: int, source_frames: int | None) -> dict[str, object]:
    return {
        "fps": 30,
        "clips": [
            {
                "id": "c1",
                "scene_id": "s1",
                "asset_id": "a1",
                "start_frame": 0,
                "in_frame": in_frame,
                "frame_count": frame_count,
                "volume": 1.0,
                "source_frames": source_frames,
            }
        ],
        "texts": [],
        "transitions": [],
    }


def test_a_video_clip_that_runs_past_its_source_is_valid_because_the_render_loops_it() -> None:
    # fonte de 4 s (120 quadros); a cena pede 6 s: o render repete o clipe, então é válido
    validate_doc(_doc(in_frame=0, frame_count=180, source_frames=120))


def test_a_clip_without_known_source_length_is_valid() -> None:
    validate_doc(_doc(in_frame=0, frame_count=180, source_frames=None))


def test_a_clip_shorter_than_one_frame_is_still_refused() -> None:
    with pytest.raises(DomainError) as error:
        validate_doc(_doc(in_frame=0, frame_count=0, source_frames=120))
    assert error.value.code == "timeline.invalid"

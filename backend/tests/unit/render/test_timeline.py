import uuid

import pytest
from pydantic import ValidationError

from autochannel.render.timeline import Timeline, canonical_json, timeline_hash

SCENE = str(uuid.uuid4())
AUDIO = str(uuid.uuid4())
CLIP = str(uuid.uuid4())


def _example() -> dict[str, object]:
    return {
        "version": 1,
        "variant": "long_16x9",
        "profile": {"width": 1280, "height": 720, "fps": 30},
        "audio": {"asset_id": AUDIO, "duration_s": 10.0},
        "scenes": [
            {
                "scene_id": SCENE,
                "index": 0,
                "start_frame": 0,
                "frame_count": 102,
                "clip": {"asset_id": CLIP, "in_s": 0.0, "motion": "fit"},
                "captions": [{"start_s": 0.0, "end_s": 1.4, "text": "Olá, tudo bem?"}],
                "transition_in": None,
                "transition_out": None,
            }
        ],
        "total_frames": 102,
    }


def test_example_round_trips_to_the_same_object() -> None:
    timeline = Timeline.model_validate(_example())

    again = Timeline.model_validate(timeline.model_dump(mode="json"))

    assert again == timeline


def test_total_frames_must_match_the_scenes() -> None:
    data = _example()
    data["total_frames"] = 300

    with pytest.raises(ValidationError):
        Timeline.model_validate(data)


def test_scenes_must_be_contiguous() -> None:
    data = _example()
    scene = dict(data["scenes"][0])  # type: ignore[index]
    scene["start_frame"] = 5
    data["scenes"] = [scene]

    with pytest.raises(ValidationError):
        Timeline.model_validate(data)


def test_image_scene_uses_ken_burns() -> None:
    data = _example()
    clip = {"asset_id": CLIP, "in_s": 0.0, "motion": "ken_burns"}
    scene = {**data["scenes"][0], "clip": clip}  # type: ignore[index]
    data["scenes"] = [scene]

    timeline = Timeline.model_validate(data)

    assert timeline.scenes[0].clip.motion == "ken_burns"


def test_unknown_motion_is_rejected() -> None:
    data = _example()
    scene = {
        **data["scenes"][0],  # type: ignore[index]
        "clip": {"asset_id": CLIP, "in_s": 0.0, "motion": "zoom"},
    }
    data["scenes"] = [scene]

    with pytest.raises(ValidationError):
        Timeline.model_validate(data)


def test_hash_is_stable_and_independent_of_key_order() -> None:
    timeline = Timeline.model_validate(_example())
    reordered = Timeline.model_validate(dict(reversed(list(_example().items()))))

    assert canonical_json(timeline) == canonical_json(reordered)
    assert timeline_hash(timeline) == timeline_hash(reordered)
    assert len(timeline_hash(timeline)) == 64

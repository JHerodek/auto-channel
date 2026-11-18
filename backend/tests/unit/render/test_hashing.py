import uuid
from dataclasses import replace
from pathlib import Path

from autochannel.render.hashing import segment_hash
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import CueSpec, SceneSpec
from autochannel.render.timeline import Caption, Clip, SceneEntry


def _entry(index: int, start_frame: int, **overrides: object) -> SceneEntry:
    values: dict[str, object] = {
        "scene_id": uuid.UUID(int=index + 1),
        "index": index,
        "start_frame": start_frame,
        "frame_count": 102,
        "clip": Clip(asset_id=uuid.UUID(int=99), in_s=0.0, motion="fit"),
        "captions": [Caption(start_s=0.0, end_s=1.4, text="Olá, tudo bem?")],
    }
    values.update(overrides)
    return SceneEntry(**values)  # type: ignore[arg-type]


def _spec(entry: SceneEntry, fps: int = 30) -> SceneSpec:
    return SceneSpec.from_entry(
        entry,
        clip_sha256="b" * 64,
        clip_path=Path("clip.mp4"),
        clip_duration_s=5.0,
        fps=fps,
    )


def test_moving_a_scene_keeps_the_same_hash() -> None:
    profile = RenderProfile()
    first = _spec(_entry(index=0, start_frame=0))
    moved = _spec(_entry(index=4, start_frame=213))

    assert segment_hash(first, profile) == segment_hash(moved, profile)


def test_changing_the_frame_count_changes_the_hash() -> None:
    profile = RenderProfile()
    base = _spec(_entry(index=0, start_frame=0))
    longer = _spec(_entry(index=0, start_frame=0, frame_count=111))

    assert segment_hash(base, profile) != segment_hash(longer, profile)


def test_changing_a_caption_changes_the_hash() -> None:
    profile = RenderProfile()
    base = _spec(_entry(index=0, start_frame=0))
    edited_caption = Caption(start_s=0.0, end_s=1.4, text="Oi!")
    edited = _spec(_entry(index=0, start_frame=0, captions=[edited_caption]))

    assert segment_hash(base, profile) != segment_hash(edited, profile)


def test_changing_the_profile_changes_the_hash() -> None:
    spec = _spec(_entry(index=0, start_frame=0))

    assert segment_hash(spec, RenderProfile()) != segment_hash(spec, RenderProfile(fps=25))


def test_cue_list_is_part_of_the_spec_identity() -> None:
    spec = _spec(_entry(index=0, start_frame=0))
    with_cue = replace(spec, captions=(CueSpec(0.0, 1.0, "x"),))

    assert segment_hash(spec, RenderProfile()) != segment_hash(with_cue, RenderProfile())

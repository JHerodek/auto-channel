import uuid

import pytest

from autochannel.domain.errors import DomainError
from autochannel.render.junctions import JunctionPiece, ScenePiece, build_montage
from autochannel.render.timeline import (
    Caption,
    Clip,
    SceneEntry,
    Timeline,
    TimelineAudio,
    TimelineProfile,
    Transition,
)

FPS = 30


def _scene(
    index: int, frames: int, start: int, *, in_s: float = 0.0, **extra: object
) -> SceneEntry:
    values: dict[str, object] = {
        "scene_id": uuid.UUID(int=index + 1),
        "index": index,
        "start_frame": start,
        "frame_count": frames,
        "clip": Clip(asset_id=uuid.UUID(int=90 + index), in_s=in_s, motion="fit"),
    }
    values.update(extra)
    return SceneEntry(**values)  # type: ignore[arg-type]


def _timeline(scenes: list[SceneEntry]) -> Timeline:
    total = sum(scene.frame_count for scene in scenes)
    return Timeline(
        profile=TimelineProfile(width=1280, height=720, fps=FPS),
        audio=TimelineAudio(asset_id=uuid.UUID(int=7), duration_s=total / FPS),
        scenes=scenes,
        total_frames=total,
    )


def _fade(duration_s: float) -> Transition:
    return Transition(kind="fade", duration_s=duration_s)


def test_without_transitions_the_montage_is_the_timeline() -> None:
    timeline = _timeline([_scene(0, 102, 0), _scene(1, 111, 102)])

    pieces = build_montage(timeline)

    assert [type(piece) for piece in pieces] == [ScenePiece, ScenePiece]
    assert [piece.frame_count for piece in pieces] == [102, 111]
    assert [piece.start_frame for piece in pieces] == [0, 102]


def test_fade_of_15_frames_becomes_16_and_splits_102_111_into_94_16_103() -> None:
    timeline = _timeline([_scene(0, 102, 0, transition_out=_fade(15 / FPS)), _scene(1, 111, 102)])

    a, junction, b = build_montage(timeline)

    assert isinstance(a, ScenePiece)
    assert isinstance(junction, JunctionPiece)
    assert isinstance(b, ScenePiece)
    assert (a.frame_count, junction.d, b.frame_count) == (94, 16, 103)
    assert (a.start_frame, junction.start_frame, b.start_frame) == (0, 94, 110)
    assert a.frame_count + junction.d + b.frame_count == 213


def test_junction_reads_the_handles_around_the_meeting_point() -> None:
    timeline = _timeline([_scene(0, 102, 0, transition_out=_fade(15 / FPS)), _scene(1, 111, 102)])

    _, junction, _ = build_montage(timeline)

    assert isinstance(junction, JunctionPiece)
    assert junction.from_scene_id == uuid.UUID(int=1)
    assert junction.to_scene_id == uuid.UUID(int=2)
    assert junction.a_tail_from_s == pytest.approx((102 - 8) / FPS)
    assert junction.b_head_from_s == pytest.approx(-8 / FPS)


def test_captions_that_fall_in_the_removed_tail_are_dropped_and_head_ones_shift() -> None:
    timeline = _timeline(
        [
            _scene(
                0,
                102,
                0,
                transition_out=_fade(15 / FPS),
                captions=[Caption(start_s=3.2, end_s=3.4, text="cauda")],
            ),
            _scene(
                1,
                111,
                102,
                captions=[Caption(start_s=0.0, end_s=0.5, text="início")],
            ),
        ]
    )

    a, _, b = build_montage(timeline)

    assert isinstance(a, ScenePiece)
    assert isinstance(b, ScenePiece)
    assert a.entry.captions == []
    assert [c.text for c in b.entry.captions] == ["início"]
    assert b.entry.captions[0].start_s == 0.0
    assert b.entry.captions[0].end_s == pytest.approx(0.5 - 8 / FPS)
    assert b.entry.clip.in_s == pytest.approx(8 / FPS)


def test_a_scene_with_transitions_on_both_sides_loses_half_of_each() -> None:
    timeline = _timeline(
        [
            _scene(0, 102, 0, transition_out=_fade(15 / FPS)),
            _scene(1, 111, 102, transition_out=_fade(15 / FPS)),
            _scene(2, 87, 213),
        ]
    )

    pieces = build_montage(timeline)

    assert sum(piece.frame_count for piece in pieces) == 300
    scene_b = pieces[2]
    assert isinstance(scene_b, ScenePiece)
    assert scene_b.frame_count == 111 - 16


def test_transition_longer_than_half_the_shorter_clip_is_refused() -> None:
    timeline = _timeline([_scene(0, 20, 0, transition_out=_fade(0.5)), _scene(1, 111, 20)])

    with pytest.raises(DomainError) as refused:
        build_montage(timeline)

    assert refused.value.code == "transition.too_long"

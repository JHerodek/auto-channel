"""Legendas de um trecho que começa dentro da cena (F3-T21): tempo do trecho, sem cues fora."""

from autochannel.pipeline.timeline import _shift_captions
from autochannel.render.timeline import Caption


def _cue(start: float, end: float, text: str = "x") -> Caption:
    return Caption(start_s=start, end_s=end, text=text)


def test_without_a_head_the_cues_are_unchanged() -> None:
    cues = [_cue(0.5, 1.5), _cue(2.0, 2.9)]

    assert _shift_captions(cues, head_s=0.0, duration_s=3.0) == cues


def test_cues_are_moved_back_by_the_head() -> None:
    shifted = _shift_captions([_cue(2.0, 2.9, "a")], head_s=1.0, duration_s=2.0)

    assert shifted == [_cue(1.0, 1.9, "a")]


def test_a_cue_that_crosses_the_start_is_clipped_to_zero() -> None:
    shifted = _shift_captions([_cue(0.5, 1.8, "a")], head_s=1.0, duration_s=2.0)

    assert shifted == [_cue(0.0, 0.8, "a")]


def test_cues_that_end_before_the_range_are_dropped() -> None:
    assert _shift_captions([_cue(0.1, 0.9)], head_s=1.0, duration_s=2.0) == []


def test_cues_past_the_range_end_are_clipped_to_its_duration() -> None:
    shifted = _shift_captions([_cue(1.5, 3.5, "a")], head_s=1.0, duration_s=1.5)

    assert shifted == [_cue(0.5, 1.5, "a")]


def test_a_video_without_a_measured_duration_is_refused() -> None:
    import uuid

    import pytest

    from autochannel.db.models.asset import Asset
    from autochannel.jobs.errors import PermanentError
    from autochannel.pipeline.timeline import _require_known_duration

    video = Asset(id=uuid.uuid4(), kind="video", duration_s=None)
    with pytest.raises(PermanentError) as error:
        _require_known_duration(video)
    assert error.value.code == "timeline.clip_duration_unknown"
    _require_known_duration(Asset(id=uuid.uuid4(), kind="image", duration_s=None))

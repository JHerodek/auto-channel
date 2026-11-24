import pytest

from autochannel.domain.errors import DomainError
from autochannel.render.junctions import even_duration, split_for_junction


def test_example_from_the_plan() -> None:
    plan = split_for_junction(102, 111, 15)
    assert (plan.a_frames, plan.junction_frames, plan.b_frames) == (94, 16, 103)
    assert plan.a_frames + plan.junction_frames + plan.b_frames == 102 + 111


def test_odd_duration_rounds_up_to_even() -> None:
    assert even_duration(15) == 16
    assert even_duration(16) == 16


def test_transition_longer_than_half_the_smaller_clip_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        split_for_junction(40, 111, 30)
    assert error.value.code == "transition.too_long"


def test_too_short_transition_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        split_for_junction(100, 100, 1)
    assert error.value.code == "transition.too_short"

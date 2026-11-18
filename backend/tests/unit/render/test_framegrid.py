import itertools

import pytest

from autochannel.render.framegrid import build_frame_grid, round_half_up


def test_worked_example_from_the_spec() -> None:
    grid = build_frame_grid([0, 3.4, 7.1, 10.0], 30)

    assert grid == [(0, 102), (102, 111), (213, 87)]
    assert sum(count for _, count in grid) == 300


def test_half_rounds_up_not_to_even() -> None:
    assert round_half_up(2.5) == 3  # round() do Python daria 2
    assert round_half_up(0.501) == 1
    assert build_frame_grid([0, 0.0167, 0.05], 30) == [(0, 1), (1, 1)]


@pytest.mark.parametrize(
    "boundaries",
    [
        [0, 1.23, 2.345, 4.0, 7.777],
        [0, 0.333, 0.667, 1.001, 3.14159, 9.999],
        [0, 0.5, 0.5001, 12.0004],
    ],
)
def test_sum_of_frame_counts_equals_rounded_total(boundaries: list[float]) -> None:
    fps = 30

    grid = build_frame_grid(boundaries, fps)

    assert sum(count for _, count in grid) == round_half_up(boundaries[-1] * fps)
    # cada cena começa exatamente onde a anterior termina: nenhum buraco nem sobreposição
    for (start, count), (next_start, _) in itertools.pairwise(grid):
        assert start + count == next_start


@pytest.mark.parametrize("boundaries", [[0, 2.0, 1.0], [0, 1.0, 1.0], [0, 3.0, 2.0, 5.0]])
def test_non_increasing_boundaries_are_rejected(boundaries: list[float]) -> None:
    with pytest.raises(ValueError, match=r"crescer|precisa"):
        build_frame_grid(boundaries, 30)


def test_first_boundary_must_be_zero() -> None:
    with pytest.raises(ValueError, match="primeira fronteira"):
        build_frame_grid([0.5, 1.0], 30)

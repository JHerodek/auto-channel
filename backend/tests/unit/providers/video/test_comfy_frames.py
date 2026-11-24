"""Quadros do Wan 2.2 (F3-T24, passo 2): formato 4n+1 para a duração pedida."""

import pytest

from autochannel.providers.video.comfyui import frames_for


@pytest.mark.parametrize(
    ("duration_s", "expected"),
    [
        (5.0, 121),  # 120 quadros arredondados para 4n+1
        (2.0, 49),
        (1.0, 25),
    ],
)
def test_frames_are_4n_plus_1_for_the_requested_duration(duration_s: float, expected: int) -> None:
    frames = frames_for(duration_s, 24)

    assert frames == expected
    assert (frames - 1) % 4 == 0

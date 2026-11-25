"""Transições suportadas lidas de `ffmpeg -h filter=xfade` (F3-T13, passo 2)."""

from collections.abc import Iterator
from typing import Any

import pytest

from autochannel.render.ffmpeg.run import Completed
from autochannel.render.ffmpeg.transitions import (
    clear_supported_cache,
    parse_xfade_transitions,
    supported_transitions,
)

HELP = """Filter xfade
  Cross fade one video with another video.
xfade AVOptions:
   transition        <int>        ..FV....... set cross fade transition (from -1 to 57)
     custom          -1           ..FV....... custom transition
     fade            0            ..FV....... fade transition
     wipeleft        1            ..FV....... wipe left transition
     fadeblack       12           ..FV....... fadeblack transition
   duration          <duration>   ..FV....... set cross fade duration (default 1)
   offset            <duration>   ..FV....... set cross fade start relative to first input
"""


@pytest.fixture(autouse=True)
def _fresh_cache() -> Iterator[None]:
    clear_supported_cache()
    yield
    clear_supported_cache()


def test_parse_reads_the_transition_enum() -> None:
    assert parse_xfade_transitions(HELP) == {"custom", "fade", "wipeleft", "fadeblack"}


async def test_only_presets_known_by_this_ffmpeg_are_offered_in_order() -> None:
    calls: list[list[str]] = []

    async def runner(args: list[str], **_: Any) -> Completed:
        calls.append(args)
        return Completed(0, HELP.encode(), "")

    first = await supported_transitions(runner=runner)
    second = await supported_transitions(runner=runner)

    assert first == ("fade", "fadeblack", "wipeleft")  # sem slideleft/dissolve neste FFmpeg
    assert second == first
    assert calls == [["-hide_banner", "-h", "filter=xfade"]]  # lido uma vez por processo

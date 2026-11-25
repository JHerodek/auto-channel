"""Crossfade de áudio nas transições (ADR-019): plano das peças, puro."""

from typing import Any

import pytest

from autochannel.domain.timeline_audio import (
    audio_crossfades,
    editor_mix,
    piece_cuts,
    piece_sample_ranges,
)
from autochannel.domain.timeline_ops import apply_op

FPS = 30
SR = 48_000
FRAMES = [30, 45, 15]
BASE: list[list[Any]] = [[f"s{i}", count] for i, count in enumerate(FRAMES)]


def _doc() -> dict[str, Any]:
    clips, start = [], 0
    for index, count in enumerate(FRAMES):
        clips.append(
            {
                "id": f"c{index + 1}",
                "scene_id": f"s{index}",
                "asset_id": "a",
                "start_frame": start,
                "in_frame": 0,
                "frame_count": count,
                "volume": 1.0,
                "source_frames": None,
                "scene_offset": 0,
            }
        )
        start += count
    return {
        "version": 2,
        "fps": FPS,
        "clips": clips,
        "texts": [],
        "transitions": [],
        "audio": {"music_volume": 0.25},
    }


def _with_transition(frames: int = 10) -> dict[str, Any]:
    op = {
        "op": "set_transition",
        "from_clip": "c1",
        "to_clip": "c2",
        "kind": "fade",
        "frame_count": frames,
    }
    doc, _ = apply_op(_doc(), op)
    return doc


def test_crossfades_follow_the_document_transitions() -> None:
    assert audio_crossfades(_doc()) == [0, 0]
    assert audio_crossfades(_with_transition(10)) == [10, 0]


def test_without_transition_the_mix_summary_is_unchanged() -> None:
    mix = editor_mix(_doc(), BASE)

    assert "crossfades" not in mix
    assert mix["pieces"] is None


def test_transition_changes_the_mix_so_the_master_is_remade() -> None:
    plain = editor_mix(_doc(), BASE)
    faded = editor_mix(_with_transition(10), BASE)
    longer = editor_mix(_with_transition(14), BASE)

    assert faded["crossfades"] == [10, 0]
    assert faded["pieces"] is not None  # com transição o mestre é sempre por peças
    assert len({str(plain), str(faded), str(longer)}) == 3


def test_crossfade_plan_keeps_the_total_samples_of_the_timeline() -> None:
    pieces = editor_mix(_with_transition(10), BASE)["pieces"]

    cuts = piece_cuts(pieces, [10, 0], FPS, SR)

    half = 5 * SR // FPS  # 5 quadros = 8000 amostras
    assert [(c.head, c.tail) for c in cuts] == [(0, half), (half, 0), (0, 0)]
    assert cuts[0].source_start == 0
    assert cuts[1].source_start == -half  # a entrada começa antes da narração: silêncio
    overlaps = [cuts[0].tail + cuts[1].head, cuts[1].tail + cuts[2].head]
    assert overlaps == [10 * SR // FPS, 0]
    total = sum(c.samples for c in cuts) - sum(overlaps)
    assert total == sum(FRAMES) * SR // FPS
    nominal = [count for _, count in piece_sample_ranges(pieces, FPS, SR)]
    assert [c.nominal for c in cuts] == nominal


def test_crossfade_window_follows_the_cumulative_grid_at_odd_rates() -> None:
    """24 fps x 44,1 kHz: amostras por quadro não inteiras; o total continua exato."""
    pieces = [
        {"scene_id": "a", "offset_frames": 3, "frame_count": 37, "volume": 1.0},
        {"scene_id": "b", "offset_frames": 0, "frame_count": 41, "volume": 1.0},
        {"scene_id": "c", "offset_frames": 7, "frame_count": 29, "volume": 1.0},
    ]

    cuts = piece_cuts(pieces, [6, 4], 24, 44_100)

    overlaps = [cuts[0].tail + cuts[1].head, cuts[1].tail + cuts[2].head]
    expected = (2 * (37 + 41 + 29) * 44_100 + 24) // 48
    assert sum(c.samples for c in cuts) - sum(overlaps) == expected


def test_one_crossfade_per_junction() -> None:
    pieces = editor_mix(_with_transition(10), BASE)["pieces"]

    with pytest.raises(ValueError, match="junção"):
        piece_cuts(pieces, [10], FPS, SR)

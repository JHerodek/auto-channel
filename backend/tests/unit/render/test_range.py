"""Recorte de trecho (F3-T21, passo 1): clipes das bordas são aparados e a soma fecha."""

import pytest

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import Doc
from autochannel.render.range import MAX_RANGE_S, slice_timeline


def _doc() -> Doc:
    return {
        "version": 2,
        "variant": "long_16x9",
        "fps": 30,
        "clips": [
            {
                "id": "c1",
                "scene_id": "s1",
                "asset_id": "a1",
                "start_frame": 0,
                "in_frame": 0,
                "frame_count": 102,
                "volume": 1.0,
                "source_frames": 300,
            },
            {
                "id": "c2",
                "scene_id": "s2",
                "asset_id": "a2",
                "start_frame": 102,
                "in_frame": 0,
                "frame_count": 111,
                "volume": 1.0,
                "source_frames": 300,
            },
        ],
        "texts": [
            {"id": "t1", "start_frame": 100, "frame_count": 60, "text": "Oi", "preset": "title"}
        ],
        "transitions": [],
        "audio": {"master_asset_id": "m1", "music_volume": 0.25},
    }


def test_range_trims_the_edge_clips_and_the_pieces_add_up() -> None:
    out = slice_timeline(_doc(), 90, 210)

    counts = [(c["id"], c["frame_count"], c["in_frame"]) for c in out["clips"]]
    assert counts == [("c1", 12, 90), ("c2", 108, 0)]
    assert sum(c["frame_count"] for c in out["clips"]) == 120
    assert out["clips"][0]["start_frame"] == 0
    assert out["clips"][1]["start_frame"] == 12


def test_text_is_clipped_and_shifted_to_the_range() -> None:
    out = slice_timeline(_doc(), 90, 210)

    assert out["texts"] == [
        {"id": "t1", "start_frame": 10, "frame_count": 60, "text": "Oi", "preset": "title"}
    ]


def test_audio_cut_is_in_exact_seconds() -> None:
    out = slice_timeline(_doc(), 90, 210)

    assert out["audio"]["cut_start_s"] == pytest.approx(3.0)
    assert out["audio"]["cut_duration_s"] == pytest.approx(4.0)


def test_a_range_longer_than_the_limit_is_refused() -> None:
    long_doc = _doc()
    long_doc["clips"][1]["frame_count"] = 600  # timeline de ~22 s
    with pytest.raises(DomainError) as error:
        slice_timeline(long_doc, 0, 400)  # 13,3 s
    assert error.value.code == "range.too_long"
    assert MAX_RANGE_S == 10


def test_a_range_outside_the_timeline_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        slice_timeline(_doc(), 200, 400)
    assert error.value.code == "range.out_of_timeline"

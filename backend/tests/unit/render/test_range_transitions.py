"""Trecho com transição na borda (F3-T21): o recorte alarga até cobrir a junção inteira."""

import uuid

from autochannel.render.range import cut_span, slice_timeline, widen_for_transitions


def _doc(transition_frames: int | None) -> dict[str, object]:
    clips = [
        {
            "id": f"c{i + 1}",
            "scene_id": f"s{i + 1}",
            "asset_id": str(uuid.UUID(int=i + 1)),
            "start_frame": i * 120,
            "in_frame": 0,
            "frame_count": 120,
            "volume": 1.0,
            "source_frames": 600,
        }
        for i in range(3)
    ]
    transitions = (
        []
        if transition_frames is None
        else [
            {
                "id": "x1",
                "from_clip": "c1",
                "to_clip": "c2",
                "kind": "fade",
                "frame_count": transition_frames,
            }
        ]
    )
    return {"fps": 30, "clips": clips, "texts": [], "transitions": transitions}


def test_a_range_that_does_not_touch_a_junction_is_not_widened() -> None:
    assert widen_for_transitions(_doc(16), 10, 60) == (10, 60)


def test_a_range_that_crosses_a_junction_gets_two_junction_lengths_on_each_side() -> None:
    # junção em 120 com 16 quadros: margem de 2d = 32 para cada lado, span [88, 152)
    assert widen_for_transitions(_doc(16), 115, 150) == (88, 152)
    assert widen_for_transitions(_doc(16), 100, 125) == (88, 152)


def test_a_range_away_from_every_junction_is_not_widened() -> None:
    assert widen_for_transitions(_doc(16), 0, 10) == (0, 10)


def test_the_widened_range_stays_inside_the_timeline() -> None:
    # junção longa (120 quadros): margem de 240 passa do início e do fim da timeline de 360
    assert widen_for_transitions(_doc(120), 10, 20) == (0, 360)


def test_the_cut_keeps_the_junction_and_both_clips() -> None:
    doc = _doc(16)

    out = cut_span(doc, 88, 150)  # type: ignore[arg-type]

    # c1 entra com 2d = 32 quadros antes da junção; c2 com 30 depois dela
    assert [clip["frame_count"] for clip in out["clips"]] == [32, 30]  # type: ignore[index]
    assert [item["id"] for item in out["transitions"]] == ["x1"]  # type: ignore[index]


def test_the_requested_range_still_has_its_length_limit() -> None:
    import pytest

    from autochannel.domain.errors import DomainError

    with pytest.raises(DomainError) as error:
        slice_timeline(_doc(None), 0, 330)  # type: ignore[arg-type]  # 11 s > 10 s
    assert error.value.code == "range.too_long"


def test_an_odd_transition_is_widened_like_its_even_rounding() -> None:
    # o render arredonda 15 para 16 (F3-T13): o alargamento tem de usar o mesmo número
    assert widen_for_transitions(_doc(15), 115, 150) == widen_for_transitions(_doc(16), 115, 150)

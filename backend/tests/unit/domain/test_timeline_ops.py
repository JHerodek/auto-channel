from typing import Any

import pytest

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import clone, validate_doc
from autochannel.domain.timeline_ops import apply_op


def _doc() -> dict[str, Any]:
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
            {"id": "t1", "start_frame": 10, "frame_count": 60, "text": "Dica 1", "preset": "title"}
        ],
        "transitions": [],
        "audio": {"master_asset_id": "m1", "music_volume": 0.25},
    }


def _starts(doc: dict[str, Any]) -> list[tuple[str, int, int]]:
    return [(c["id"], c["start_frame"], c["frame_count"]) for c in doc["clips"]]


def test_split_second_part_takes_the_in_point() -> None:
    doc, _ = apply_op(_doc(), {"op": "split", "clip": "c2", "at_frame": 150})
    assert _starts(doc) == [("c1", 0, 102), ("c2", 102, 48), ("c3", 150, 63)]
    assert doc["clips"][2]["in_frame"] == 48


def test_trim_end_shortens_and_moves_the_next_clip() -> None:
    doc, _ = apply_op(_doc(), {"op": "trim", "clip": "c1", "edge": "end", "delta": -12})
    assert _starts(doc) == [("c1", 0, 90), ("c2", 90, 111)]


def test_move_reorders_and_recomputes_starts() -> None:
    doc, _ = apply_op(_doc(), {"op": "move", "clip": "c2", "to_index": 0})
    assert _starts(doc) == [("c2", 0, 111), ("c1", 111, 102)]


def test_delete_closes_the_gap() -> None:
    doc, _ = apply_op(_doc(), {"op": "delete", "clip": "c1", "ripple": True})
    assert _starts(doc) == [("c2", 0, 111)]


def test_add_text_and_volume() -> None:
    doc, _ = apply_op(
        _doc(),
        {
            "op": "add_text",
            "start_frame": 90,
            "frame_count": 60,
            "text": "Nova",
            "preset": "lower_third",
        },
    )
    doc, _ = apply_op(doc, {"op": "set_volume", "clip": "c1", "volume": 0.6})
    assert any(t["text"] == "Nova" for t in doc["texts"])
    assert doc["clips"][0]["volume"] == 0.6


def test_transition_between_neighbours_only() -> None:
    doc, _ = apply_op(
        _doc(),
        {
            "op": "set_transition",
            "from_clip": "c1",
            "to_clip": "c2",
            "kind": "fade",
            "frame_count": 16,
        },
    )
    assert doc["transitions"][0]["kind"] == "fade"
    with pytest.raises(DomainError):
        apply_op(
            _doc(),
            {
                "op": "set_transition",
                "from_clip": "c2",
                "to_clip": "c1",
                "kind": "fade",
                "frame_count": 15,
            },
        )


def _with_fade(doc: dict[str, Any]) -> dict[str, Any]:
    faded, _ = apply_op(
        doc,
        {
            "op": "set_transition",
            "from_clip": "c1",
            "to_clip": "c2",
            "kind": "fade",
            "frame_count": 16,
        },
    )
    return faded


def test_moving_a_clip_with_a_transition_names_the_clips_and_the_fix() -> None:
    """Regressão: o erro era o genérico da validação ('transição só entre vizinhos')."""
    with pytest.raises(DomainError) as caught:
        apply_op(_with_fade(_doc()), {"op": "move", "clip": "c2", "to_index": 0})
    error = caught.value
    assert error.code == "timeline.move_breaks_transition"
    assert error.status == 422
    assert error.detail is not None
    assert "c2" in error.detail
    assert "c1" in error.detail
    assert "Remova a transição antes de mover" in error.detail


def test_moving_a_clip_between_a_transition_pair_is_refused_with_the_pair() -> None:
    doc, _ = apply_op(_doc(), {"op": "split", "clip": "c2", "at_frame": 150})  # c1, c2, c3
    with pytest.raises(DomainError) as caught:
        apply_op(_with_fade(doc), {"op": "move", "clip": "c3", "to_index": 1})
    assert caught.value.code == "timeline.move_breaks_transition"
    assert caught.value.detail is not None
    assert "entre os clipes c1 e c2" in caught.value.detail


def test_moving_a_clip_away_from_an_unrelated_transition_is_allowed() -> None:
    doc, _ = apply_op(_doc(), {"op": "split", "clip": "c2", "at_frame": 150})  # c1, c2, c3
    moved, _ = apply_op(_with_fade(doc), {"op": "move", "clip": "c3", "to_index": 2})
    assert [c["id"] for c in moved["clips"]] == ["c1", "c2", "c3"]


@pytest.mark.parametrize(
    "op",
    [
        {"op": "split", "clip": "c1", "at_frame": 0},
        {"op": "split", "clip": "c1", "at_frame": 102},
        {"op": "trim", "clip": "c1", "edge": "end", "delta": -102},
        {"op": "trim", "clip": "c1", "edge": "end", "delta": 500},
        {"op": "move", "clip": "c1", "to_index": 5},
        {"op": "set_volume", "clip": "c1", "volume": 3},
        {"op": "split", "clip": "nope", "at_frame": 10},
        {"op": "explode"},
    ],
)
def test_invalid_operations_are_refused(op: dict[str, Any]) -> None:
    with pytest.raises(DomainError):
        apply_op(_doc(), op)


def test_inverse_restores_the_previous_document() -> None:
    before = _doc()
    after, inverse = apply_op(before, {"op": "split", "clip": "c2", "at_frame": 150})
    restored, _ = apply_op(after, inverse)
    assert restored == before


def test_valid_document_passes_validation() -> None:
    validate_doc(clone(_doc()))


def test_odd_transition_duration_is_refused() -> None:
    # A junção divide a duração em metades iguais (F3-T13): só duração par.
    with pytest.raises(DomainError):
        apply_op(
            _doc(),
            {
                "op": "set_transition",
                "from_clip": "c1",
                "to_clip": "c2",
                "kind": "fade",
                "frame_count": 15,
            },
        )


def test_trim_start_of_a_text_moves_its_in_point_without_touching_clips() -> None:
    updated, _ = apply_op(_doc(), {"op": "trim", "clip": "t1", "edge": "start", "delta": 5})

    assert updated["texts"][0]["start_frame"] == 15
    assert updated["texts"][0]["frame_count"] == 55
    assert _starts(updated) == _starts(_doc())  # clipes intactos


def test_trim_that_zeroes_a_text_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        apply_op(_doc(), {"op": "trim", "clip": "t1", "edge": "end", "delta": -60})
    assert error.value.code == "timeline.trim_too_far"


def test_move_text_sets_its_start_frame_only() -> None:
    updated, _ = apply_op(_doc(), {"op": "move", "clip": "t1", "to_frame": 100})

    assert updated["texts"][0]["start_frame"] == 100
    assert _starts(updated) == _starts(_doc())


def test_delete_text_does_not_close_gaps_between_clips() -> None:
    updated, _ = apply_op(_doc(), {"op": "delete", "clip": "t1", "ripple": True})

    assert updated["texts"] == []
    assert _starts(updated) == _starts(_doc())


def test_set_audio_changes_only_the_given_fields() -> None:
    updated, _ = apply_op(_doc(), {"op": "set_audio", "music_volume": 0.18, "fade_out_frames": 45})

    assert updated["audio"] == {
        "master_asset_id": "m1",
        "music_volume": 0.18,
        "fade_out_frames": 45,
    }


def test_set_audio_out_of_range_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        apply_op(_doc(), {"op": "set_audio", "music_volume": 1.5})
    assert error.value.code == "timeline.audio_out_of_range"


def test_set_audio_unknown_field_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        apply_op(_doc(), {"op": "set_audio", "reverb": 0.3})
    assert error.value.code == "timeline.unknown_audio_field"


def test_set_audio_is_reversible() -> None:
    before = _doc()
    _, inverse = apply_op(before, {"op": "set_audio", "duck_ratio": 4})

    restored, _ = apply_op(_doc(), inverse)
    assert restored["audio"] == before["audio"]


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_add_text_refuses_empty_text(text: str) -> None:
    """O render recusa texto vazio (`TextItem.text`): o editor recusa antes, com 422."""
    with pytest.raises(DomainError) as error:
        apply_op(
            _doc(),
            {
                "op": "add_text",
                "start_frame": 0,
                "frame_count": 30,
                "text": text,
                "preset": "title",
            },
        )
    assert error.value.status == 422
    assert any(item["field"].endswith(".text") for item in error.value.errors)


def test_validate_doc_refuses_a_stored_empty_text() -> None:
    doc = _doc()
    doc["texts"][0]["text"] = ""
    with pytest.raises(DomainError):
        validate_doc(doc)

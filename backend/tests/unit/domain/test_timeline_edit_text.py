"""Operação `edit_text`: troca texto/preset no lugar, com desfazer e *rebase*."""

from typing import Any

import pytest

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_history import apply_and_record, empty_history, undo
from autochannel.domain.timeline_ops import CLIENT_OPS, apply_op
from autochannel.domain.timeline_rebase import rebase
from tests.unit.domain.test_timeline_ops import _doc


def test_edit_text_changes_text_and_preset_in_place() -> None:
    doc, _ = apply_op(
        _doc(), {"op": "edit_text", "id": "t1", "text": "Dica 2", "preset": "lower_third"}
    )

    assert doc["texts"] == [
        {
            "id": "t1",
            "start_frame": 10,
            "frame_count": 60,
            "text": "Dica 2",
            "preset": "lower_third",
        }
    ]
    assert "edit_text" in CLIENT_OPS


def test_edit_text_is_one_undo_step() -> None:
    original = _doc()
    doc, history = apply_and_record(
        original, empty_history(), {"op": "edit_text", "id": "t1", "text": "Outro"}
    )

    restored, _ = undo(doc, history)

    assert restored == original


@pytest.mark.parametrize(
    ("op", "code"),
    [
        ({"op": "edit_text", "id": "t1", "text": "  "}, "timeline.invalid"),
        ({"op": "edit_text", "id": "t1", "text": "x" * 81}, "timeline.invalid"),
        ({"op": "edit_text", "id": "t1", "preset": "giant"}, "timeline.invalid"),
        ({"op": "edit_text", "id": "t9", "text": "x"}, "timeline.unknown_text"),
        ({"op": "edit_text", "id": "c1", "text": "x"}, "timeline.unknown_text"),
        ({"op": "edit_text", "id": "t1"}, "timeline.invalid_op"),
        ({"op": "edit_text", "id": "t1", "text": None}, "timeline.invalid_op"),
        ({"op": "edit_text", "text": "x"}, "timeline.invalid_op"),
    ],
)
def test_edit_text_validates(op: dict[str, object], code: str) -> None:
    with pytest.raises(DomainError) as error:
        apply_op(_doc(), op)
    assert error.value.code == code
    assert error.value.status == 422


def test_rebase_replays_add_then_edit_on_the_new_render() -> None:
    old = _doc()
    old["texts"] = []
    log: list[dict[str, Any]] = [
        {"op": "add_text", "start_frame": 0, "frame_count": 30, "text": "A", "preset": "title"},
        {"op": "edit_text", "id": "t1", "text": "B"},
    ]
    new = _doc()
    new["texts"] = []

    rebased, conflicts, applied = rebase(old, log, new, {"s1": "s1", "s2": "s2"})

    assert conflicts == []
    assert applied == log
    assert [(t["id"], t["text"]) for t in rebased["texts"]] == [("t1", "B")]

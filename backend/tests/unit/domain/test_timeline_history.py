import pytest

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_history import (
    apply_and_record,
    can_redo,
    can_undo,
    empty_history,
    redo,
    undo,
)
from tests.unit.domain.test_timeline_ops import _doc


def test_split_then_undo_restores_the_original_document() -> None:
    original = _doc()
    doc, history = apply_and_record(
        original, empty_history(), {"op": "split", "clip": "c2", "at_frame": 150}
    )

    restored, history = undo(doc, history)

    assert restored == original
    assert can_redo(history)
    assert not can_undo(history)


def test_undo_then_redo_returns_to_the_post_split_state() -> None:
    doc, history = apply_and_record(
        _doc(), empty_history(), {"op": "split", "clip": "c2", "at_frame": 150}
    )
    after_split = doc

    doc, history = undo(doc, history)
    doc, history = redo(doc, history)

    assert doc == after_split


def test_a_new_operation_clears_the_redo_stack() -> None:
    doc, history = apply_and_record(
        _doc(), empty_history(), {"op": "split", "clip": "c2", "at_frame": 150}
    )
    doc, history = undo(doc, history)

    doc, history = apply_and_record(
        doc, history, {"op": "trim", "clip": "c1", "edge": "end", "delta": -5}
    )

    assert not can_redo(history)
    with pytest.raises(DomainError) as error:
        redo(doc, history)
    assert error.value.code == "timeline.nothing_to_redo"


def test_undo_with_empty_history_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        undo(_doc(), empty_history())
    assert error.value.code == "timeline.nothing_to_undo"

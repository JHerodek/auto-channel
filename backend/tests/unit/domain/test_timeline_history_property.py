"""Desfazer exato com histórico leve (F3-T11b): a inversa é delta, não o documento inteiro."""

import json
from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_history import (
    MAX_HISTORY_BYTES,
    apply_and_record,
    empty_history,
    record,
    redo,
    undo,
)
from autochannel.domain.timeline_ops import apply_op
from autochannel.domain.timeline_patch import apply_patch, make_patch
from tests.unit.domain.test_timeline_ops_property import _doc, op_strategy

text_ops = st.fixed_dictionaries(
    {
        "op": st.just("add_text"),
        "start_frame": st.integers(min_value=0, max_value=200),
        "frame_count": st.integers(min_value=1, max_value=60),
        "text": st.text(min_size=1, max_size=10),
        "preset": st.sampled_from(["title", "lower_third", "caption_top"]),
    }
)
audio_ops = st.fixed_dictionaries(
    {"op": st.just("set_audio"), "music_volume": st.floats(min_value=0, max_value=1)}
)


@settings(derandomize=True, max_examples=80, deadline=None)
@given(st.lists(st.one_of(op_strategy, text_ops, audio_ops), max_size=40))
def test_n_operations_then_n_undos_return_to_the_original_document(
    ops: list[dict[str, Any]],
) -> None:
    original = _doc()
    doc, history = original, empty_history()
    states = [original]
    for op in ops:
        try:
            doc, history = apply_and_record(doc, history, op)
        except DomainError:
            continue
        states.append(doc)

    for expected in reversed(states[:-1]):
        doc, history = undo(doc, history)
        assert doc == expected
    assert doc == original
    for expected in states[1:]:  # e refazer tudo chega exatamente ao fim
        doc, history = redo(doc, history)
        assert doc == expected


def _big_doc(clips: int = 80) -> dict[str, Any]:
    doc = _doc()
    doc["clips"] = [
        {**doc["clips"][0], "id": f"c{index + 1}", "start_frame": index * 90, "frame_count": 90}
        for index in range(clips)
    ]
    doc["base_scenes"] = [[f"s{index}", 90] for index in range(clips)]
    return doc


def _size(value: Any) -> int:
    return len(json.dumps(value))


def test_undo_entry_is_a_small_delta_not_the_whole_document() -> None:
    doc = _big_doc()

    _, inverse = apply_op(doc, {"op": "set_volume", "clip": "c40", "volume": 0.5})
    _, trim_inverse = apply_op(doc, {"op": "trim", "clip": "c79", "edge": "end", "delta": -10})

    assert _size(inverse) < 200
    assert _size(trim_inverse) < _size(doc) / 20


def test_patch_keeps_value_types_and_order() -> None:
    src: dict[str, Any] = {"a": 1, "items": [{"id": "x", "v": 1}, {"id": "y", "v": 2}], "f": [1, 2]}
    dst: dict[str, Any] = {
        "a": 1.0,
        "items": [{"id": "y", "v": 2}, {"id": "z", "v": 3}],
        "g": True,
    }

    out = apply_patch(src, make_patch(src, dst))

    assert out == dst
    assert isinstance(out["a"], float)
    assert src["items"][0] == {"id": "x", "v": 1}  # a origem não muda


def test_history_json_stays_under_the_byte_budget() -> None:
    history = empty_history()
    filler = {"op": "patch", "patch": ["=", "x" * (MAX_HISTORY_BYTES // 4)]}
    for index in range(10):
        history = record(history, {"op": "set_audio", "n": index}, filler)

    assert _size(history["undo"]) <= MAX_HISTORY_BYTES
    assert history["undo"][-1]["op"] == {"op": "set_audio", "n": 9}  # a mais nova fica

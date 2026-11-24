"""Propriedade (F3-T11a passo 4): qualquer sequência de operações válidas mantém o documento válido.

Sementes fixas em CI (`derandomize=True`). Operações inválidas são descartadas, como faria a UI.
"""

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from autochannel.domain.errors import DomainError
from autochannel.domain.timeline_doc import total_frames, validate_doc
from autochannel.domain.timeline_ops import apply_op


def _doc() -> dict[str, Any]:
    clips = []
    start = 0
    for index, frames in enumerate([90, 75, 120, 60, 105]):
        clips.append(
            {
                "id": f"c{index + 1}",
                "scene_id": f"s{index + 1}",
                "asset_id": f"a{index + 1}",
                "start_frame": start,
                "in_frame": 0,
                "frame_count": frames,
                "volume": 1.0,
                "source_frames": 600,
            }
        )
        start += frames
    return {
        "version": 2,
        "variant": "long_16x9",
        "fps": 30,
        "clips": clips,
        "texts": [],
        "transitions": [],
        "audio": {"master_asset_id": "m1", "music_volume": 0.25},
    }


op_strategy = st.one_of(
    st.fixed_dictionaries(
        {
            "op": st.just("trim"),
            "clip": st.sampled_from([f"c{i}" for i in range(1, 6)]),
            "edge": st.sampled_from(["start", "end"]),
            "delta": st.integers(min_value=-40, max_value=40),
        }
    ),
    st.fixed_dictionaries(
        {
            "op": st.just("split"),
            "clip": st.sampled_from([f"c{i}" for i in range(1, 6)]),
            "at_frame": st.integers(min_value=0, max_value=600),
        }
    ),
    st.fixed_dictionaries(
        {
            "op": st.just("move"),
            "clip": st.sampled_from([f"c{i}" for i in range(1, 6)]),
            "to_index": st.integers(min_value=0, max_value=4),
        }
    ),
    st.fixed_dictionaries(
        {
            "op": st.just("delete"),
            "clip": st.sampled_from([f"c{i}" for i in range(1, 6)]),
            "ripple": st.just(True),
        }
    ),
    st.fixed_dictionaries(
        {
            "op": st.just("set_volume"),
            "clip": st.sampled_from([f"c{i}" for i in range(1, 6)]),
            "volume": st.floats(min_value=0, max_value=2),
        }
    ),
)


@settings(derandomize=True, max_examples=60, deadline=None)
@given(st.lists(op_strategy, max_size=30))
def test_any_sequence_of_valid_operations_keeps_the_document_valid(
    ops: list[dict[str, Any]],
) -> None:
    doc = _doc()
    expected_total = total_frames(doc)
    for op in ops:
        try:
            new_doc, _inverse = apply_op(doc, op)
        except DomainError:
            continue  # a UI não envia operação inválida; aqui só descartamos
        doc = new_doc
        validate_doc(doc)
        if op["op"] in ("delete", "trim"):  # essas duas mudam a duração de propósito
            expected_total = total_frames(doc)
        else:
            assert total_frames(doc) == expected_total

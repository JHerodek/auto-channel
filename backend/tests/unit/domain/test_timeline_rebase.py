"""*Rebase* da timeline (F3-T20, passos 1-2): casar cenas e reaplicar edições com conflitos."""

from typing import Any

from autochannel.domain.timeline_doc import Doc
from autochannel.domain.timeline_rebase import match_scenes, rebase


def _scene(sid: str, position: int, narration: str, content_hash: str) -> dict[str, Any]:
    return {
        "id": sid,
        "position": position,
        "narration_text": narration,
        "content_hash": content_hash,
    }


OLD = [
    _scene("hook", 0, "Você dorme mal? Veja isto agora.", "h-hook"),
    _scene("A", 1, "O sono profundo acontece nas primeiras horas da noite.", "h-A"),
    _scene("B", 2, "Evite telas antes de deitar porque a luz atrasa o sono.", "h-B"),
    _scene("cta", 3, "Inscreva-se para mais dicas de descanso.", "h-cta"),
]
NEW = [
    _scene("hook", 0, "Você dorme mal? Veja isto agora.", "h-hook"),
    _scene("A2", 1, "O sono profundo acontece nas primeiras horas da noite, sempre.", "h-A2"),
    _scene("B", 2, "Evite telas antes de deitar porque a luz atrasa o sono.", "h-B"),
    _scene("C", 3, "Um chá de camomila ajuda a relaxar antes de dormir.", "h-C"),
    _scene("cta", 4, "Inscreva-se para mais dicas de descanso.", "h-cta"),
]


def test_identical_scenes_match_by_hash_and_rewritten_ones_by_position() -> None:
    mapping = match_scenes(OLD, NEW)

    assert mapping == {"hook": "hook", "A": "A2", "B": "B", "cta": "cta"}
    assert "C" not in mapping.values()  # a cena nova não veio de nenhuma antiga


def test_a_scene_that_left_the_script_maps_to_none() -> None:
    mapping = match_scenes(OLD, [NEW[0], NEW[2]])

    assert mapping["A"] is None
    assert mapping["cta"] is None


def test_unrelated_narration_is_not_matched() -> None:
    mapping = match_scenes(
        [OLD[1]], [_scene("Z", 0, "Receita de bolo de cenoura com cobertura.", "x")]
    )

    assert mapping == {"A": None}


def _doc(clips: list[tuple[str, str, int]], texts: list[dict[str, Any]] | None = None) -> Doc:
    start = 0
    rows = []
    for clip_id, scene_id, frames in clips:
        rows.append(
            {
                "id": clip_id,
                "scene_id": scene_id,
                "asset_id": f"a-{scene_id}",
                "start_frame": start,
                "in_frame": 0,
                "frame_count": frames,
                "volume": 1.0,
                "source_frames": 300,
            }
        )
        start += frames
    return {
        "version": 2,
        "variant": "long_16x9",
        "fps": 30,
        "clips": rows,
        "texts": texts or [],
        "transitions": [],
        "audio": {"master_asset_id": "m1", "music_volume": 0.25},
    }


OLD_DOC = _doc([("c-hook", "hook", 90), ("c-A", "A", 120), ("c-B", "B", 90), ("c-cta", "cta", 60)])
NEW_DOC = _doc(
    [
        ("n-hook", "hook", 90),
        ("n-A", "A2", 150),
        ("n-B", "B", 90),
        ("n-C", "C", 60),
        ("n-cta", "cta", 60),
    ]
)
MAPPING: dict[str, str | None] = {"hook": "hook", "A": "A2", "B": "B", "cta": "cta"}


def test_trim_on_a_mapped_scene_lands_on_the_new_clip() -> None:
    log = [{"op": "trim", "clip": "c-A", "edge": "end", "delta": -30}]

    doc, conflicts, _ = rebase(OLD_DOC, log, NEW_DOC, MAPPING)

    assert conflicts == []
    assert next(c for c in doc["clips"] if c["id"] == "n-A")["frame_count"] == 120


def test_edit_on_a_removed_scene_becomes_a_scene_removed_conflict() -> None:
    old_with_x = _doc([("c-hook", "hook", 90), ("c-X", "X", 60)])
    log = [{"op": "trim", "clip": "c-X", "edge": "end", "delta": -10}]

    _, conflicts, _ = rebase(old_with_x, log, NEW_DOC, {"hook": "hook", "X": None})

    assert conflicts == [{"code": "scene_removed", "op": "trim"}]


def test_trim_that_no_longer_fits_is_reported_and_not_applied_halfway() -> None:
    log = [{"op": "trim", "clip": "c-cta", "edge": "end", "delta": -100}]

    doc, conflicts, _ = rebase(OLD_DOC, log, NEW_DOC, MAPPING)

    # o conflito leva o clipe, a borda e o aparo pedido: a tela vai ao clipe e aplica até o limite
    assert conflicts == [
        {"code": "trim_clamped", "op": "trim", "clip": "n-cta", "edge": "end", "delta": "-100"}
    ]
    assert next(c for c in doc["clips"] if c["id"] == "n-cta")["frame_count"] == 60


def test_transition_between_a_mapped_and_a_removed_clip_is_an_orphan() -> None:
    log = [
        {
            "op": "set_transition",
            "from_clip": "c-B",
            "to_clip": "c-X",
            "kind": "fade",
            "frame_count": 10,
        }
    ]

    _, conflicts, _ = rebase(OLD_DOC, log, NEW_DOC, {**MAPPING, "X": None})

    assert conflicts == [{"code": "transition_orphan", "op": "set_transition"}]


def test_audio_edit_is_kept_through_the_rebase() -> None:
    doc, conflicts, _ = rebase(
        OLD_DOC, [{"op": "set_audio", "music_volume": 0.1}], NEW_DOC, MAPPING
    )

    assert conflicts == []
    assert doc["audio"]["music_volume"] == 0.1


def test_text_is_kept_through_the_rebase() -> None:
    text = {"op": "add_text", "start_frame": 0, "frame_count": 30, "text": "Oi", "preset": "title"}

    doc, conflicts, _ = rebase(OLD_DOC, [text], NEW_DOC, MAPPING)

    assert conflicts == []
    assert [t["text"] for t in doc["texts"]] == ["Oi"]


def test_a_locked_scene_is_never_replaced_by_a_rewritten_one() -> None:
    """F3-T03/T20: cena travada só casa com ela mesma, intacta (mesmo `content_hash`)."""
    locked_a = {**OLD[1], "locked": True}

    mapping = match_scenes([OLD[0], locked_a, OLD[2], OLD[3]], NEW)

    assert mapping["A"] is None  # A2 é a narração reescrita: não substitui a cena travada
    assert mapping["B"] == "B"


def test_a_locked_scene_that_came_back_intact_keeps_its_edits() -> None:
    locked_b = {**OLD[2], "locked": True}
    assert match_scenes([locked_b], NEW) == {"B": "B"}
    log = [{"op": "trim", "clip": "c-B", "edge": "end", "delta": -30}]

    doc, conflicts, _ = rebase(OLD_DOC, log, NEW_DOC, MAPPING, locked_scenes=frozenset({"B"}))

    assert conflicts == []
    assert next(c for c in doc["clips"] if c["id"] == "n-B")["frame_count"] == 60


def test_edit_on_a_locked_scene_that_changed_is_an_explicit_conflict() -> None:
    log = [{"op": "trim", "clip": "c-A", "edge": "end", "delta": -30}]
    mapping = {**MAPPING, "A": None}

    doc, conflicts, applied = rebase(OLD_DOC, log, NEW_DOC, mapping, locked_scenes=frozenset({"A"}))

    assert conflicts == [{"code": "scene_locked_changed", "op": "trim", "scene": "A"}]
    assert applied == []
    # a edição não foi parar noutra cena: o clipe de A2 continua com a duração do render novo
    assert next(c for c in doc["clips"] if c["id"] == "n-A")["frame_count"] == 150

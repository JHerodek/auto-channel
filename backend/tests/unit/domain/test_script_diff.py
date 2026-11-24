from autochannel.domain.script_diff import diff_scripts, word_diff


def test_added_words_are_marked_as_insert() -> None:
    changes = word_diff("Durma bem todas as noites", "Durma bem todas as noites sem telas")
    assert [c.op for c in changes] == ["equal", "insert"]
    assert changes[-1].text == "sem telas"


def test_same_text_is_unchanged() -> None:
    result = diff_scripts(["Oi", "Tchau"], ["Oi", "Tchau"])
    assert [d.status for d in result] == ["unchanged", "unchanged"]


def test_edited_scene_keeps_its_position() -> None:
    result = diff_scripts(["Durma bem todas as noites"], ["Durma bem todas as noites sem telas"])
    assert result[0].status == "edited"
    assert result[0].before_position == 0
    assert result[0].after_position == 0


def test_scene_added_at_the_end_when_counts_differ() -> None:
    before = ["Primeira cena sobre o sono noturno.", "Segunda cena sobre a rotina."]
    after = [
        "Primeira cena sobre o sono noturno.",
        "Segunda cena sobre a rotina antes de dormir.",
        "Terceira cena totalmente nova sobre cafeína.",
    ]
    statuses = [d.status for d in diff_scripts(before, after)]
    assert statuses == ["unchanged", "edited", "added"]


def test_scene_removed_when_counts_differ() -> None:
    before = [
        "Cena de abertura bem longa sobre o sono.",
        "Cena que será removida depois.",
        "Final.",
    ]
    after = ["Cena de abertura bem longa sobre o sono.", "Final."]
    statuses = [d.status for d in diff_scripts(before, after)]
    assert statuses == ["unchanged", "removed", "unchanged"]

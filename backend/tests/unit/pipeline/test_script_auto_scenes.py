"""Regra automática de origem por seção (F3-T27): o hook nasce com vídeo por IA, o resto é stock."""

from autochannel.pipeline.script import visual_source_for


def test_only_the_chosen_sections_start_as_ai_video() -> None:
    ai = frozenset({"hook"})

    assert visual_source_for("hook", ai) == "ai_video"
    assert visual_source_for("body", ai) == "stock"
    assert visual_source_for("cta", ai) == "stock"


def test_nothing_is_ai_when_the_module_is_off() -> None:
    assert visual_source_for("hook", frozenset()) == "stock"

"""Regra automática do visual por tipo de cena (F3-T27, passo 1): tabela de casos."""

from autochannel.pipeline.visual_rule import AutoState, VisualChoice, choose_visual
from autochannel.settings.schemas import VideoGenSettings

ALL_OK = AutoState(comfy_reachable=True, budget_ok=True, production_seconds_left=10)


def _cfg(**overrides: object) -> VideoGenSettings:
    values: dict[str, object] = {
        "enabled": True,
        "preferred": ["comfyui", "veo"],
        "veo": {"model": "m"},
        **overrides,
    }
    return VideoGenSettings.model_validate(values)


def test_hook_with_comfyui_up_uses_comfyui() -> None:
    assert choose_visual("hook", _cfg(), ALL_OK) == VisualChoice("ai_video", "comfyui")


def test_comfyui_down_falls_to_veo_only_with_the_paid_opt_in() -> None:
    state = AutoState(comfy_reachable=False, budget_ok=True, production_seconds_left=10)

    assert choose_visual("hook", _cfg(auto_paid=True), state) == VisualChoice("ai_video", "veo")
    assert choose_visual("hook", _cfg(auto_paid=False), state) == VisualChoice("stock")


def test_veo_needs_budget_and_seconds_left() -> None:
    cfg = _cfg(auto_paid=True)
    no_budget = AutoState(comfy_reachable=False, budget_ok=False, production_seconds_left=10)
    no_seconds = AutoState(comfy_reachable=False, budget_ok=True, production_seconds_left=2)

    assert choose_visual("hook", cfg, no_budget) == VisualChoice("stock")
    assert choose_visual("hook", cfg, no_seconds) == VisualChoice("stock")


def test_both_down_is_stock() -> None:
    state = AutoState(comfy_reachable=False, budget_ok=False, production_seconds_left=0)
    assert choose_visual("hook", _cfg(auto_paid=True), state) == VisualChoice("stock")


def test_sections_outside_the_auto_list_stay_stock() -> None:
    assert choose_visual("body", _cfg(), ALL_OK) == VisualChoice("stock")
    assert choose_visual("cta", _cfg(auto_scenes=["hook", "cta"]), ALL_OK).provider == "comfyui"


def test_disabled_video_generation_is_stock() -> None:
    assert choose_visual("hook", _cfg(enabled=False), ALL_OK) == VisualChoice("stock")


def test_locked_scene_or_own_clip_is_kept() -> None:
    assert choose_visual("hook", _cfg(), ALL_OK, locked=True) == VisualChoice("keep")
    assert choose_visual("hook", _cfg(), ALL_OK, has_override=True) == VisualChoice("keep")

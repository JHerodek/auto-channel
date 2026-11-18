import pytest

from autochannel.domain.errors import DomainError
from autochannel.pipeline.script_schema import validate_script, word_budget
from autochannel.providers.llm.prompts.schemas import ScriptOut


def _scene(
    section: str, seconds: float, text: str = "Uma narração curta e clara para o vídeo."
) -> dict[str, object]:
    return {
        "section": section,
        "narration_text": text,
        "caption_text": "legenda",
        "visual_query_en": "calm night bedroom",
        "target_duration_s": seconds,
    }


def _script(scenes: list[dict[str, object]]) -> ScriptOut:
    return ScriptOut.model_validate(
        {
            "hook": "Você dorme mal?",
            "summary": "Resumo do vídeo.",
            "cta": "Inscreva-se.",
            "disclaimer": "Não substitui um profissional de saúde.",
            "scenes": scenes,
        }
    )


def _valid_scenes() -> list[dict[str, object]]:
    # 480 s de alvo com cenas de 30 s (o máximo por cena): 1 hook + 14 body + 1 cta = 16 cenas
    body = [_scene("body", 30.0) for _ in range(14)]
    return [_scene("hook", 30.0), *body, _scene("cta", 30.0)]


def test_valid_script_passes() -> None:
    validate_script(_script(_valid_scenes()), target_duration_s=480)


def test_missing_hook_at_start_is_rejected() -> None:
    scenes = _valid_scenes()
    scenes[0]["section"] = "body"
    with pytest.raises(DomainError) as info:
        validate_script(_script(scenes), target_duration_s=480)
    assert info.value.code == "script.invalid"
    assert any(item["field"] == "scenes[0].section" for item in info.value.errors)


def test_total_duration_outside_tolerance_is_rejected() -> None:
    scenes = [_scene("hook", 30.0), *[_scene("body", 30.0) for _ in range(7)], _scene("cta", 30.0)]
    with pytest.raises(DomainError) as info:  # 9 cenas = 270 s, para alvo de 480 s
        validate_script(_script(scenes), target_duration_s=480)
    assert any(item["field"] == "scenes" for item in info.value.errors)


def test_long_narration_is_rejected() -> None:
    scenes = _valid_scenes()
    scenes[2]["narration_text"] = " ".join(["palavra"] * 61)
    with pytest.raises(DomainError):
        validate_script(_script(scenes), target_duration_s=480)


def test_word_budget_follows_the_pace() -> None:
    assert word_budget(480) == 1200

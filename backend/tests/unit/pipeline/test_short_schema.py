import pytest

from autochannel.domain.errors import DomainError
from autochannel.pipeline.script_schema import short_word_budget, validate_short
from autochannel.providers.llm.prompts.schemas import ScriptOut


def _scene(
    section: str, seconds: float, text: str = "Uma frase curta para o Short."
) -> dict[str, object]:
    return {
        "section": section,
        "narration_text": text,
        "caption_text": "legenda",
        "visual_query_en": "calm night bedroom",
        "target_duration_s": seconds,
    }


def _short(scenes: list[dict[str, object]]) -> ScriptOut:
    return ScriptOut.model_validate(
        {
            "hook": "Você dorme mal?",
            "summary": "Resumo do Short.",
            "cta": "Veja o vídeo completo.",
            "disclaimer": "Não substitui um profissional de saúde.",
            "scenes": scenes,
        }
    )


def test_short_of_40_seconds_with_five_scenes_passes() -> None:
    scenes = [
        _scene("hook", 3.0),
        _scene("body", 9.0),
        _scene("body", 9.0),
        _scene("body", 9.0),
        _scene("cta", 10.0),
    ]
    validate_short(_short(scenes))


def test_short_longer_than_55_seconds_is_refused() -> None:
    scenes = [
        _scene("hook", 3.0),
        _scene("body", 20.0),
        _scene("body", 20.0),
        _scene("cta", 27.0),
    ]
    with pytest.raises(DomainError) as error:
        validate_short(_short(scenes))
    assert error.value.code == "script.short_too_long"


def test_short_shorter_than_20_seconds_is_refused() -> None:
    scenes = [_scene("hook", 3.0), _scene("body", 5.0), _scene("cta", 5.0)]
    with pytest.raises(DomainError) as error:
        validate_short(_short(scenes))
    assert error.value.code == "script.short_too_short"


def test_hook_longer_than_three_seconds_is_refused() -> None:
    scenes = [_scene("hook", 5.0), _scene("body", 15.0), _scene("cta", 15.0)]
    with pytest.raises(DomainError) as error:
        validate_short(_short(scenes))
    assert error.value.code == "script.invalid"


def test_more_than_six_scenes_is_refused() -> None:
    body = [_scene("body", 5.0) for _ in range(5)]
    scenes = [_scene("hook", 3.0), *body, _scene("cta", 5.0)]
    with pytest.raises(DomainError) as error:
        validate_short(_short(scenes))
    assert error.value.code == "script.invalid"


def test_narration_longer_than_25_words_is_refused() -> None:
    long_text = " ".join(["palavra"] * 26)
    scenes = [_scene("hook", 3.0), _scene("body", 15.0, long_text), _scene("cta", 10.0)]
    with pytest.raises(DomainError) as error:
        validate_short(_short(scenes))
    assert error.value.code == "script.invalid"


def test_short_word_budget_uses_2_7_words_per_second() -> None:
    assert short_word_budget(40) == 108

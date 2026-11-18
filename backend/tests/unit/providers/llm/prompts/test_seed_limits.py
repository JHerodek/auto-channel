"""Os prompts das seeds precisam citar os mesmos limites que a validação aplica à saída."""

from autochannel.pipeline.script_schema import MAX_NARRATION_WORDS
from autochannel.providers.llm.prompts.loader import load_seed_files


def _seed(kind: str) -> dict[str, object]:
    return next(seed for seed in load_seed_files() if seed["kind"] == kind)


def test_ideation_prompt_states_the_keyword_limit_of_the_schema() -> None:
    # IdeaOut.keywords aceita 1 a 8; pedir mais gera saída inválida e falha o job.
    assert "de 1 a 8 palavras-chave" in str(_seed("ideation")["user_template"])


def test_script_prompt_states_the_narration_word_limit() -> None:
    # validate_script reprova cenas com mais de MAX_NARRATION_WORDS palavras.
    assert f"no máximo {MAX_NARRATION_WORDS} palavras" in str(_seed("script_long")["user_template"])

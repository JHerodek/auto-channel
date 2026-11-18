"""Validação de domínio do roteiro (pura): estrutura, duração e tamanho das narrações."""

from autochannel.domain.errors import DomainError
from autochannel.providers.llm.prompts.schemas import ScriptOut

WORDS_PER_MINUTE = 150  # pt-BR, narração de vídeo educativo
DURATION_TOLERANCE = 0.15  # ±15% sobre o alvo
MAX_NARRATION_WORDS = 60


def word_budget(target_duration_s: float) -> int:
    """Palavras para o prompt: ~2,5 por segundo (≈150 por minuto). 480 s → 1200."""
    return round(target_duration_s * WORDS_PER_MINUTE / 60)


def validate_script(script: ScriptOut, target_duration_s: float) -> None:
    """Levanta `DomainError` listando todos os problemas (em `errors`), ou não faz nada."""
    problems: list[dict[str, str]] = []
    scenes = script.scenes
    if scenes[0].section != "hook":
        problems.append(
            {"field": "scenes[0].section", "message": "a primeira cena deve ser o hook"}
        )
    if scenes[-1].section != "cta":
        problems.append(
            {
                "field": f"scenes[{len(scenes) - 1}].section",
                "message": "a última cena deve ser o CTA",
            }
        )
    total = sum(scene.target_duration_s for scene in scenes)
    low = target_duration_s * (1 - DURATION_TOLERANCE)
    high = target_duration_s * (1 + DURATION_TOLERANCE)
    if not low <= total <= high:
        problems.append(
            {
                "field": "scenes",
                "message": f"duração total {total:.0f} s fora de {low:.0f} a {high:.0f} s "
                f"(alvo {target_duration_s:.0f} s)",
            }
        )
    for index, scene in enumerate(scenes):
        words = len(scene.narration_text.split())
        if words > MAX_NARRATION_WORDS:
            problems.append(
                {
                    "field": f"scenes[{index}].narration_text",
                    "message": f"{words} palavras (máximo {MAX_NARRATION_WORDS})",
                }
            )
    if problems:
        raise DomainError(
            code="script.invalid",
            title="Roteiro fora das regras",
            status=422,
            errors=problems,
        )

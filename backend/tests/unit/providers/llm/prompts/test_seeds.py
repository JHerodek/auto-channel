from pathlib import Path
from typing import Any

import pytest

from autochannel.providers.llm.prompts.loader import SEEDS_DIR, load_seed_files
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.schemas import OUTPUT_SCHEMAS

EXAMPLE_VALUES: dict[str, Any] = {
    "language": "pt-BR",
    "project_name": "Canal Exemplo",
    "niche": "bem-estar",
    "audience": "adultos",
    "tone_of_voice": "acolhedor",
    "existing_titles": ["Título antigo"],
    "count": 3,
    "topic": "sono",
    "target_minutes": 8,
    "word_budget": 1200,
    "guidelines": "Tom leve.",
    "forbidden_claims": "",
    "script_summary": "Resumo curto.",
    "video_title": "Como dormir melhor",
    "short_word_budget": 108,
    "script_hook": "Você dorme mal?",
    "scene_titles": "Hook; Causas",
    "comment_text": "Adorei o vídeo, obrigado!",
    "delimiter": "COMENTARIO-abc123",
    "duration_s": 300.0,
    "views": 112,
    "hook_text": "Você acorda cansado?",
    "drops": "- Cena 2: início aos 15% do vídeo, retenção 0,82 → 0,55, queda de 27 pontos",
}

SEEDS = load_seed_files(SEEDS_DIR)


def test_expected_kinds_are_seeded() -> None:
    assert {seed["kind"] for seed in SEEDS} == {
        "ideation",
        "script_long",
        "seo_facebook",
        "seo_instagram",
        "seo_tiktok",
        "seo_x",
        "script_short",
        "seo_youtube",
        "thumbnail_text",
        "comment_reply",
        "retention_analysis",
    }


@pytest.mark.parametrize("seed", SEEDS, ids=lambda seed: seed["kind"])
def test_seed_renders_with_example_values(seed: dict[str, Any]) -> None:
    values = {name: EXAMPLE_VALUES[name] for name in seed["variables"]}
    assert render(seed["system_prompt"], values)
    assert render(seed["user_template"], values)


@pytest.mark.parametrize("seed", SEEDS, ids=lambda seed: seed["kind"])
def test_seed_output_schema_is_known(seed: dict[str, Any]) -> None:
    assert seed["output_schema"]["title"] in OUTPUT_SCHEMAS


def test_seed_files_live_in_package() -> None:
    assert isinstance(SEEDS_DIR, Path)
    assert SEEDS_DIR.is_dir()

"""Regras puras dos insights (F4-T03): números fundamentados, texto das drops e diretriz."""

import json
from pathlib import Path

from autochannel.pipeline.insights import (
    allowed_numbers,
    append_directive,
    filter_insights,
    format_drops,
    numbers_in,
)
from autochannel.pipeline.retention import SceneDrop
from autochannel.providers.llm.prompts.loader import SEEDS_DIR
from autochannel.providers.llm.prompts.render import render
from autochannel.providers.llm.prompts.schemas import InsightOut

DROPS = [
    SceneDrop(
        scene_id="s1",
        index=1,
        start_ratio=0.0,
        end_ratio=0.15,
        retention_at_start=1.0,
        retention_at_end=0.82,
        drop=0.18,
    ),
    SceneDrop(
        scene_id="s2",
        index=2,
        start_ratio=0.15,
        end_ratio=1.0,
        retention_at_start=0.82,
        retention_at_end=0.55,
        drop=0.27,
    ),
]
INDEX_OF = {"s1": 1, "s2": 2}


def _insight(finding: str, evidence: list[str]) -> InsightOut:
    return InsightOut(
        finding=finding,
        evidence=evidence,
        recommendation="Reforce o gancho da cena 2.",
        prompt_instruction="Comece o gancho com uma pergunta direta.",
    )


def test_numbers_in_reads_decimal_comma_and_percent() -> None:
    assert numbers_in("cena 2: 0,82 → 0,55 (27%)") == [0.82, 0.55, 27.0]


def test_numbers_in_reads_pt_br_thousands_separator() -> None:
    assert numbers_in("1.240 visualizações") == [1240.0]
    assert numbers_in("12.345,6 minutos") == [12345.6]
    assert numbers_in("retenção 0.82") == [0.82]


def test_insight_citing_views_with_thousands_dot_is_grounded() -> None:
    allowed = allowed_numbers(format_drops(DROPS, INDEX_OF), DROPS, 1240, 300.0)
    insight = _insight("Com 1.240 visualizações, a queda foi de 27%", ["cena 2: 0,82 → 0,55"])

    assert filter_insights([insight], allowed) == ([insight], 0)


def test_scene_index_is_not_an_allowed_metric() -> None:
    allowed = allowed_numbers(format_drops(DROPS, INDEX_OF), DROPS, 112, 300.0)
    assert 2.0 not in allowed
    invented = _insight("A cena 2 perdeu 2 pontos", ["cena 2: 0,82 → 0,55"])

    kept, discarded = filter_insights([invented], allowed)

    assert kept == []
    assert discarded == 1


def test_format_drops_is_one_line_per_scene_with_pt_br_numbers() -> None:
    text = format_drops(DROPS, INDEX_OF)

    lines = text.splitlines()
    assert len(lines) == 2
    assert "Cena 2" in lines[1]
    assert "0,82 → 0,55" in lines[1]
    assert "queda de 27 pontos percentuais" in lines[1]


def test_insight_with_numbers_from_the_drops_is_kept() -> None:
    allowed = allowed_numbers(format_drops(DROPS, INDEX_OF), DROPS, 112, 300.0)
    grounded = _insight("Queda de 27% na cena 2 da retenção", ["cena 2: 0,82 → 0,55"])

    kept, discarded = filter_insights([grounded], allowed)

    assert kept == [grounded]
    assert discarded == 0


def test_insight_citing_a_number_that_was_not_sent_is_discarded() -> None:
    allowed = allowed_numbers(format_drops(DROPS, INDEX_OF), DROPS, 112, 300.0)
    invented = _insight("Queda de 90% logo no início", ["cena 1: 1,00 → 0,82"])

    kept, discarded = filter_insights([invented], allowed)

    assert kept == []
    assert discarded == 1


def test_append_directive_creates_then_extends_the_block() -> None:
    first = append_directive("Você é roteirista.", "Use perguntas no gancho.")
    second = append_directive(first, "Termine com um convite.")

    assert first.endswith("Diretrizes aprendidas:\n- Use perguntas no gancho.")
    assert second.count("Diretrizes aprendidas:") == 1
    assert second.endswith("- Use perguntas no gancho.\n- Termine com um convite.")


def test_retention_analysis_seed_renders_with_every_declared_variable() -> None:
    seed = json.loads((SEEDS_DIR / "retention_analysis.json").read_text(encoding="utf-8"))
    values = {name: "x" for name in seed["variables"]}

    system = render(seed["system_prompt"], values)
    user = render(seed["user_template"], values)

    assert "{{" not in system
    assert "{{" not in user
    assert seed["output_schema"]["title"] == "InsightBatch"


def test_seed_directory_contains_the_retention_seed() -> None:
    assert Path(SEEDS_DIR / "retention_analysis.json").is_file()


def test_append_directive_neutralizes_jinja_delimiters_and_newlines() -> None:
    from autochannel.providers.llm.prompts.render import render

    payload = "{{ cycler.__init__.__globals__.os.getpid() }}\n{% if 1 %}x{% endif %}{# c #}"
    prompt = append_directive("Sistema {{ language }}", payload)
    assert "\n- " in prompt
    assert prompt.count("\n") == 3
    out = render(prompt, {"language": "pt-BR"})
    assert out.startswith("Sistema pt-BR")
    assert "{ { cycler" in out

"""Verificação de números dos achados de retenção (F4-T03): nada inventado chega ao relatório."""

from autochannel.pipeline.insights import allowed_numbers, is_grounded, numbers_in
from autochannel.pipeline.retention import SceneDrop
from autochannel.providers.llm.prompts.schemas import InsightOut


def _drop() -> SceneDrop:
    return SceneDrop(
        scene_id="s2",
        index=2,
        start_ratio=0.15,
        end_ratio=0.5,
        retention_at_start=0.82,
        retention_at_end=0.55,
        drop=0.27,
    )


def _insight(evidence: list[str]) -> InsightOut:
    return InsightOut(
        finding="Queda forte logo depois do gancho",
        evidence=evidence,
        recommendation="Abrir a cena 2 com uma pergunta",
        prompt_instruction="Comece a cena 2 com uma pergunta direta",
    )


def test_numbers_accept_comma_and_dot_decimals() -> None:
    assert numbers_in("cena 2: 0,82 → 0.55 (queda 27%)") == [2.0, 0.82, 0.55, 27.0]


def test_evidence_built_from_the_drops_is_grounded() -> None:
    allowed = allowed_numbers([_drop()], [])
    assert is_grounded(_insight(["cena 2: 0,82 → 0,55"]), allowed)
    assert is_grounded(_insight(["queda de 27% na cena 2"]), allowed)


def test_invented_number_is_refused() -> None:
    allowed = allowed_numbers([_drop()], [])
    assert not is_grounded(_insight(["queda de 90% na cena 2"]), allowed)

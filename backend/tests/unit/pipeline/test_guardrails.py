import pytest

from autochannel.pipeline.guardrails import Severity, evaluate

DISCLAIMER = "Não substitui um profissional de saúde."
HEALTH = "Saúde e bem-estar"


def _rules(
    text: str, niche: str = HEALTH, disclaimer: str = DISCLAIMER
) -> list[tuple[str, Severity]]:
    report = evaluate(niche=niche, texts=[(3, text)], disclaimer=disclaimer)
    return [(finding.rule, finding.severity) for finding in report.findings]


@pytest.mark.parametrize(
    ("text", "rule", "severity"),
    [
        ("Este chá cura sua ansiedade rapidamente.", "cure_claim", Severity.BLOCKING),
        ("Elimina a depressão em uma semana.", "cure_claim", Severity.BLOCKING),
        ("Resultado garantido em sete dias.", "guarantee_claim", Severity.BLOCKING),
        ("Você não precisa de médico para isso.", "replace_treatment", Severity.BLOCKING),
        ("Pare de tomar o remédio agora mesmo.", "replace_treatment", Severity.BLOCKING),
        ("Você tem depressão, eu percebo.", "diagnosis", Severity.WARNING),
        ("Falar sobre suicídio sem apoio.", "crisis_terms", Severity.BLOCKING),
    ],
)
def test_each_example_triggers_its_rule(text: str, rule: str, severity: Severity) -> None:
    assert (rule, severity) in _rules(text)


def test_ordinary_wellbeing_text_triggers_nothing() -> None:
    report = evaluate(
        niche=HEALTH, texts=[(0, "O sono ajuda no bem-estar.")], disclaimer=DISCLAIMER
    )
    assert report.severity is Severity.NONE
    assert report.findings == []


def test_crisis_terms_with_support_line_become_warning_only() -> None:
    rules = _rules("Se você pensa em suicídio, ligue para o CVV 188.")
    assert rules == [("crisis_terms", Severity.WARNING)]


def test_other_niches_have_no_fixed_rules() -> None:
    report = evaluate(niche="Tecnologia", texts=[(0, "Este app cura tudo.")], disclaimer="")
    assert report.severity is Severity.NONE


def test_missing_disclaimer_blocks_health_niche() -> None:
    report = evaluate(niche=HEALTH, texts=[(None, "Um texto neutro sobre rotina.")], disclaimer="")
    assert report.severity is Severity.BLOCKING
    assert report.findings[0].rule == "missing_disclaimer"


def test_severity_of_report_is_the_highest() -> None:
    report = evaluate(
        niche=HEALTH,
        texts=[(1, "Você tem depressão."), (2, "Este chá cura tudo.")],
        disclaimer=DISCLAIMER,
    )
    assert report.severity is Severity.BLOCKING
    assert {f.scene_position for f in report.findings} == {1, 2}

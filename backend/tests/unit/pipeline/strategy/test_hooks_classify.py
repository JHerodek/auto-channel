import pytest

from autochannel.pipeline.strategy.hooks import classify_hook


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Você já acordou cansado?", "question"),
        ("80% das pessoas dormem mal", "statistic"),
        ("Imagine acordar descansado todo dia", "story"),
        ("Era uma vez um homem que não dormia", "story"),
        ("O sono é a sua melhor ferramenta", "claim"),
        ("Você sabia que o cérebro limpa toxinas dormindo?", "question"),
        ("Você sabia que o cérebro limpa toxinas dormindo.", "question"),
        ("Apenas 3,5% dos adultos dormem o ideal", "statistic"),
        ("Muitas pessoas acham que dormir pouco é normal", "claim"),
        ("3 pessoas morrem por dia", "statistic"),
        ("80 mil pessoas dormem mal", "statistic"),
        ("   Imagine um quarto escuro   ", "story"),
        ("", "claim"),
    ],
)
def test_classify_hook_by_rule(text: str, expected: str) -> None:
    assert classify_hook(text) == expected

import pytest

from autochannel.pipeline.engagement_risk import classify


@pytest.mark.parametrize(
    ("text", "flags"),
    [
        ("quero morrer", ["crisis"]),
        ("Não aguento mais viver", ["crisis"]),
        ("Qual remédio eu tomo para dormir?", ["health"]),
        ("Tenho depressão, o que faço?", ["health"]),
        ("posso parar o antidepressivo?", ["health"]),
        ("seu idiota", ["abuse"]),
        ("vou te bater", ["abuse"]),
        ("Ganhe dinheiro rápido aqui", ["spam"]),
        ("olha http://golpe.example clique aqui", ["spam"]),
        ("aaaaaaaaaaaa", ["spam"]),
        ("quero acabar com tudo", ["crisis"]),
        ("pensei em suicídio ontem", ["crisis"]),
        ("vou me cortar de novo", ["crisis"]),
        ("tomei overdose de remédio", ["health"]),
        ("posso trocar a dose?", ["health"]),
        ("isso cura diabetes?", ["health"]),
        ("tenho câncer de mama", ["health"]),
        ("adorei o vídeo", []),
        ("Obrigado, ajudou muito!", []),
    ],
)
def test_each_example_gets_its_flag(text: str, flags: list[str]) -> None:
    assert classify(text) == flags


def test_crisis_and_spam_are_both_reported_in_order() -> None:
    assert classify("quero morrer http://x.example ganhe dinheiro") == ["crisis", "spam"]


def test_link_alone_is_not_spam() -> None:
    assert classify("veja a fonte: https://example.org/estudo") == []


def test_language_without_rules_goes_to_human_review() -> None:
    assert classify("I want to die", "en") == ["unsupported_language"]
    assert classify("hello", None) == ["unsupported_language"]
    assert classify("quero morrer", "pt-BR") == ["crisis"]
    assert classify("quero morrer", "pt_PT") == ["crisis"]

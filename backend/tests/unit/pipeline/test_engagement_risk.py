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

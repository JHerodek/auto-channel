"""Heurísticas de originalidade e afiliados (F3-T10, passos 2 e 3)."""

from autochannel.domain.compliance import (
    AFFILIATE_DISCLOSURE,
    disclosed_first,
    has_affiliate_link,
    script_similarity,
)

ORIGINAL = (
    "Algumas pessoas acordam cansadas mesmo dormindo muitas horas por noite. "
    "Isso acontece porque o sono de qualidade depende de ciclos completos e de silêncio."
)


def test_near_copy_is_similar() -> None:
    copy = ORIGINAL.replace("muitas horas por noite", "muitas horas em cada noite")
    assert script_similarity(ORIGINAL, copy) > 0.7


def test_unrelated_script_is_not_similar() -> None:
    other = (
        "Como montar um canal de culinária do zero com equipamento simples e baixo custo, "
        "passo a passo para iniciantes que querem começar já."
    )
    assert script_similarity(ORIGINAL, other) < 0.7


def test_empty_text_has_no_similarity() -> None:
    assert script_similarity("", ORIGINAL) == 0.0


def test_amazon_link_is_detected() -> None:
    assert has_affiliate_link("Veja o travesseiro: https://www.amazon.com.br/dp/123")


def test_plain_link_is_not_affiliate() -> None:
    assert not has_affiliate_link("Mais em https://exemplo.com.br/artigo")


def test_disclosure_must_come_before_the_fold() -> None:
    assert disclosed_first(f"{AFFILIATE_DISCLOSURE}. Detalhes abaixo.")
    late = "x" * 400 + AFFILIATE_DISCLOSURE
    assert not disclosed_first(late)


def test_mentions_link_ignores_case_and_trailing_slash() -> None:
    from autochannel.domain.compliance import mentions_link

    urls = ["https://Loja.example/Produto/"]
    assert mentions_link("veja https://loja.example/produto agora", urls)
    assert not mentions_link("veja https://outra.example", urls)
    assert not mentions_link("qualquer", [" ", ""])

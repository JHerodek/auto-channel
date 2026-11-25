"""Legenda das redes sem YouTube e aviso de conteúdo gerado por IA (F5-T16)."""

from autochannel.pipeline import seo
from autochannel.pipeline.seo import (
    ai_notice,
    assemble_caption,
    build_attribution_block,
    with_ai_notice,
)

CREDITS = [("Ana", "pexels")]


def test_caption_carries_niche_notice_attribution_and_hashtags() -> None:
    attribution = build_attribution_block(CREDITS, "")

    text = assemble_caption(
        "Durma melhor.",
        ["#sono", "#rotina"],
        max_chars=2200,
        disclaimer="Não substitui orientação médica.",
        attribution=attribution,
    )

    assert text.startswith("Durma melhor.")
    assert "Não substitui orientação médica." in text
    assert "Ana" in text  # atribuição do banco de mídia
    assert text.endswith("#sono #rotina")  # hashtags por último


def test_affiliate_disclosure_opens_the_caption() -> None:
    text = assemble_caption(
        "Durma melhor.", [], max_chars=2200, affiliate_disclosure="Link de afiliado."
    )
    assert text.splitlines()[0] == "Link de afiliado."


def test_hashtags_already_written_in_the_text_are_not_repeated() -> None:
    # O prompt do TikTok pede as hashtags dentro do texto.
    text = assemble_caption("Durma melhor #sono", ["#SONO", "#rotina"], max_chars=2200)
    assert text.count("#sono") + text.count("#SONO") == 1
    assert "#rotina" in text


def test_hashtags_are_dropped_first_when_the_limit_is_tight() -> None:
    base = assemble_caption("Durma melhor.", [], max_chars=2200, disclaimer="Aviso do nicho.")

    text = assemble_caption(
        "Durma melhor.", ["#sono"], max_chars=len(base) + 2, disclaimer="Aviso do nicho."
    )

    assert text == base  # as hashtags saem, o aviso obrigatório fica
    assert "Aviso do nicho." in text


def test_mandatory_blocks_are_never_cut_even_over_the_limit() -> None:
    text = assemble_caption("x" * 50, ["#a"], max_chars=10, disclaimer="Aviso do nicho.")
    assert "Aviso do nicho." in text  # quem recusa é a validação de tamanho, não o corte


def test_ai_notice_is_added_once_for_synthetic_content() -> None:
    once = with_ai_notice("Durma melhor.", True, "pt-BR")
    twice = with_ai_notice(once, True, "pt-BR")

    assert once.endswith(ai_notice("pt-BR"))
    assert twice == once


def test_ai_notice_is_not_added_to_real_content() -> None:
    assert with_ai_notice("Durma melhor.", False, "pt-BR") == "Durma melhor."


def test_ai_notice_follows_the_project_language_with_a_portuguese_fallback() -> None:
    assert ai_notice("en-US") == seo.AI_NOTICES["en"]
    assert ai_notice("es") == seo.AI_NOTICES["es"]
    assert ai_notice("ja") == seo.AI_NOTICES["pt"]


def test_empty_caption_still_gets_the_notice() -> None:
    assert with_ai_notice("", True, "pt-BR") == ai_notice("pt-BR")

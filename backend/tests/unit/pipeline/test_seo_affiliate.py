"""Bloco de afiliados na descrição do SEO (F4-T07): link sempre com o aviso de divulgação."""

from autochannel.pipeline.seo import assemble_description, build_affiliate_block

AVISO = "Este vídeo contém links de afiliado; ganho uma comissão sem custo extra para você."


def test_active_link_comes_with_its_disclosure() -> None:
    block = build_affiliate_block([("Livro", "https://exemplo.com/livro", AVISO)])
    assert AVISO in block
    assert "Livro: https://exemplo.com/livro" in block


def test_link_without_disclosure_is_left_out() -> None:
    block = build_affiliate_block([("Livro", "https://exemplo.com/livro", "   ")])
    assert block == ""


def test_non_http_url_is_left_out() -> None:
    block = build_affiliate_block([("Golpe", "javascript:alert(1)", AVISO)])
    assert block == ""


def test_disclosure_is_listed_once_for_several_links() -> None:
    block = build_affiliate_block(
        [("A", "https://a.example/x", AVISO), ("B", "https://b.example/y", AVISO)]
    )
    assert block.count(AVISO) == 1
    assert "A: https://a.example/x" in block
    assert "B: https://b.example/y" in block


def test_description_puts_affiliate_block_after_intro() -> None:
    block = build_affiliate_block([("Livro", "https://exemplo.com/livro", AVISO)])
    text = assemble_description("Intro.", [], None, "Aviso geral.", ["#sono"], "", block)
    assert text.index("Intro.") < text.index(AVISO) < text.index("Aviso geral.")
    assert "https://exemplo.com/livro" in text


def test_description_without_affiliates_is_unchanged() -> None:
    text = assemble_description("Intro.", [], None, "Aviso.", ["#sono"], "Vídeos: X (Pexels)")
    assert text == "Intro.\n\nAviso.\n\nVídeos: X (Pexels)\n\n#sono"

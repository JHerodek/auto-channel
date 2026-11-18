from autochannel.pipeline.seo import assemble_description, build_attribution_block


def test_same_author_is_listed_once() -> None:
    credits = [("Jane Doe", "pexels"), ("John Roe", "pexels"), ("Jane Doe", "pexels")]
    assert build_attribution_block(credits) == "Vídeos: Jane Doe, John Roe (Pexels)"


def test_no_credits_means_empty_block() -> None:
    assert build_attribution_block([]) == ""


def test_attribution_goes_before_the_hashtags() -> None:
    text = assemble_description(
        "Intro.", [], None, "Aviso.", ["#sono"], "Vídeos: Jane Doe (Pexels)"
    )
    assert text.index("Vídeos:") < text.index("#sono")
    assert text.index("Aviso.") < text.index("Vídeos:")

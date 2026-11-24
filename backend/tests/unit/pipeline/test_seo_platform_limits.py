"""Limites de SEO por plataforma (F5-T02): funções puras, sem rede."""

import pytest

from autochannel.pipeline.seo_rules import validate_seo


@pytest.mark.parametrize(
    ("platform", "caption", "hashtags", "expected"),
    [
        ("instagram", "a" * 2300, ["#sono"], ["caption_too_long"]),
        ("instagram", "Legenda curta e informativa.", ["#h"] * 31, ["too_many_hashtags"]),
        ("instagram", "Legenda curta e informativa.", ["#sono", "#rotina"], []),
        ("x", "a" * 281, [], ["caption_too_long"]),
        ("x", "a" * 280, [], []),
        ("tiktok", "   ", [], ["caption_empty"]),
        ("facebook", "Descrição do vídeo.", [], []),
    ],
)
def test_caption_limits_per_platform(
    platform: str, caption: str, hashtags: list[str], expected: list[str]
) -> None:
    problems = validate_seo(platform, title="", description=caption, tags=[], hashtags=hashtags)
    assert problems == expected


def test_youtube_keeps_its_own_rules() -> None:
    problems = validate_seo("youtube", title="x" * 101, description="ok", tags=[], hashtags=["#a"])
    assert problems == ["title_too_long"]


def test_unknown_platform_is_an_error() -> None:
    with pytest.raises(ValueError, match="sem limites de legenda"):
        validate_seo("myspace", title="", description="x", tags=[], hashtags=[])

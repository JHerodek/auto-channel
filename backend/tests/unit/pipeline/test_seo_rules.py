from autochannel.pipeline.seo_rules import validate_youtube_seo


def test_valid_metadata_has_no_problems() -> None:
    assert validate_youtube_seo("Como dormir melhor", "Descrição curta.", ["sono"], ["#sono"]) == []


def test_title_of_101_characters_is_too_long() -> None:
    assert validate_youtube_seo("a" * 101, "x", [], []) == ["title_too_long"]


def test_title_of_100_characters_is_fine() -> None:
    assert validate_youtube_seo("a" * 100, "x", [], []) == []


def test_description_limit_is_in_utf8_bytes() -> None:
    accented = "ç" * 2600  # 2600 caracteres, mas 5200 bytes em UTF-8
    assert validate_youtube_seo("Título", accented, [], []) == ["description_too_long"]
    assert validate_youtube_seo("Título", "a" * 4999, [], []) == []


def test_tag_budget_counts_quotes_for_spaced_tags() -> None:
    spaced = ["a" * 40 + " b"] * 11  # 43 cada com as aspas: 473
    assert validate_youtube_seo("Título", "x", spaced, []) == []
    assert validate_youtube_seo("Título", "x", [*spaced, "c" * 30], []) == ["tags_too_long"]


def test_more_than_three_hashtags_is_flagged() -> None:
    assert validate_youtube_seo("Título", "x", [], ["#a", "#b", "#c", "#d"]) == [
        "too_many_hashtags"
    ]


def test_angle_brackets_in_title_are_forbidden() -> None:
    assert validate_youtube_seo("Oi <b>", "x", [], []) == ["title_forbidden_chars"]

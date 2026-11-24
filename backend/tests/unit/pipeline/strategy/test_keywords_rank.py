from autochannel.pipeline.strategy.keywords import (
    KeywordHit,
    normalize_term,
    rank,
)


def test_example_from_ficha_scores_082_and_052_with_title_penalty() -> None:
    hits = [
        KeywordHit("como dormir melhor", "llm", 0.8),
        KeywordHit("como dormir melhor", "youtube", 0.6),
    ]

    ranked = rank(hits, existing_titles=[])
    assert len(ranked) == 1
    assert ranked[0].score == 0.82
    assert ranked[0].sources == ("llm", "youtube")
    assert ranked[0].popularity == 0.7
    assert ranked[0].in_titles is False

    penalized = rank(hits, existing_titles=["Como dormir melhor em 5 passos"])
    assert penalized[0].score == 0.52
    assert penalized[0].in_titles is True


def test_accents_case_and_punctuation_merge_into_one_term() -> None:
    hits = [
        KeywordHit("Sono Profundo!", "llm", 0.5),
        KeywordHit("sono   profundo", "youtube", 0.5),
        KeywordHit("SONO PROFUNDO", "llm", 0.5),
    ]

    ranked = rank(hits, existing_titles=[])

    assert len(ranked) == 1
    assert ranked[0].key == "sono profundo"
    assert ranked[0].term == "Sono Profundo!"
    assert ranked[0].sources == ("llm", "youtube")


def test_accent_is_removed_when_merging() -> None:
    assert normalize_term("Ação  Rápida?") == "acao rapida"
    hits = [KeywordHit("Ação rápida", "llm", 0.4), KeywordHit("acao rapida", "llm", 0.6)]

    ranked = rank(hits, existing_titles=[])

    assert len(ranked) == 1
    assert ranked[0].popularity == 0.5


def test_source_share_uses_total_distinct_sources() -> None:
    hits = [
        KeywordHit("chá", "llm", None),
        KeywordHit("café", "youtube", None),
        KeywordHit("café", "fake", None),
    ]

    ranked = {item.key: item for item in rank(hits, existing_titles=[])}

    # Sem popularidade, só a fração de fontes conta: 3 fontes no total.
    assert ranked["cafe"].score == round(0.4 * 2 / 3, 4)
    assert ranked["cha"].score == round(0.4 * 1 / 3, 4)
    assert ranked["cafe"].popularity is None


def test_result_is_sorted_by_score_then_key() -> None:
    hits = [
        KeywordHit("beta", "llm", 0.2),
        KeywordHit("alfa", "llm", 0.9),
        KeywordHit("gama", "llm", 0.2),
    ]

    ranked = rank(hits, existing_titles=[])

    assert [item.key for item in ranked] == ["alfa", "beta", "gama"]


def test_popularity_is_clamped_to_unit_interval() -> None:
    ranked = rank([KeywordHit("x teste", "llm", 3.0)], existing_titles=[])
    assert ranked[0].popularity == 1.0


def test_empty_or_blank_terms_are_ignored() -> None:
    assert rank([], existing_titles=["qualquer"]) == []
    assert rank([KeywordHit("!!!", "llm", 0.9)], existing_titles=[]) == []


def test_title_match_is_whole_words_only() -> None:
    hits = [KeywordHit("sono", "llm", 0.8)]

    ranked = rank(hits, existing_titles=["Sonolência crônica"])

    assert ranked[0].in_titles is False

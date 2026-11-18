import itertools

from autochannel.providers.align.matching import match_words
from autochannel.providers.tts.port import WordTiming


def _heard(*items: tuple[str, float, float]) -> list[WordTiming]:
    return [WordTiming(w, s, e) for w, s, e in items]


def _is_monotonic(timings: list[WordTiming]) -> bool:
    return all(a.start_s <= b.start_s for a, b in itertools.pairwise(timings))


def test_missing_word_is_interpolated_between_neighbours() -> None:
    script = ["Olá", "tudo", "bem", "com", "você"]
    heard = _heard(("Olá", 0.0, 0.4), ("tudo", 0.4, 0.7), ("bem", 0.7, 1.0), ("você", 1.2, 1.6))

    result = match_words(script, heard)

    assert [t.word for t in result] == script
    assert (result[3].start_s, result[3].end_s) == (1.0, 1.2)
    assert (result[4].start_s, result[4].end_s) == (1.2, 1.6)
    assert _is_monotonic(result)


def test_identical_transcript_copies_times() -> None:
    script = ["um", "dois", "três"]
    heard = _heard(("um", 0.0, 0.3), ("dois", 0.3, 0.6), ("três", 0.6, 0.9))

    result = match_words(script, heard)

    assert [(t.start_s, t.end_s) for t in result] == [(0.0, 0.3), (0.3, 0.6), (0.6, 0.9)]


def test_empty_transcript_distributes_uniformly_over_total() -> None:
    result = match_words(["a", "b", "c", "d"], [], total_s=4.0)

    assert [(t.start_s, t.end_s) for t in result] == [
        (0.0, 1.0),
        (1.0, 2.0),
        (2.0, 3.0),
        (3.0, 4.0),
    ]


def test_changed_word_still_matches_by_replace() -> None:
    script = ["bem", "vindo"]
    heard = _heard(("ben", 0.0, 0.5), ("vindo", 0.5, 1.0))

    result = match_words(script, heard)

    assert (result[0].start_s, result[0].end_s) == (0.0, 0.5)
    assert (result[1].start_s, result[1].end_s) == (0.5, 1.0)


def test_extra_heard_words_are_ignored_and_length_matches_script() -> None:
    script = ["ola", "mundo"]
    heard = _heard(("uh", 0.0, 0.2), ("ola", 0.2, 0.6), ("mundo", 0.6, 1.0), ("eh", 1.0, 1.2))

    result = match_words(script, heard)

    assert len(result) == len(script)
    assert (result[1].start_s, result[1].end_s) == (0.6, 1.0)
    assert _is_monotonic(result)

"""Legendas ASS por segmento (F1-T18): tempo, chunker e arquivo ASS."""

from pathlib import Path

import pytest

from autochannel.render.captions import (
    Cue,
    WordSpan,
    ass_time,
    chunk_cues,
    write_ass,
)
from autochannel.render.profile import RenderProfile

GOLDEN = Path(__file__).resolve().parents[2] / "golden" / "captions_basic.ass"


def _words(text: str, step: float = 0.3) -> list[WordSpan]:
    return [WordSpan(word, i * step, (i + 1) * step) for i, word in enumerate(text.split())]


def test_ass_time_formats_centiseconds() -> None:
    assert ass_time(3.456) == "0:00:03.46"
    assert ass_time(62.0) == "0:01:02.00"
    assert ass_time(3725.5) == "1:02:05.50"


def test_ass_time_clamps_negative_values_to_zero() -> None:
    assert ass_time(-0.2) == "0:00:00.00"


def test_chunk_breaks_after_sentence_punctuation() -> None:
    cues = chunk_cues(_words("Olá, tudo bem com você? Hoje vamos falar de sono."))

    assert [c.text for c in cues] == ["Olá, tudo bem com você?", "Hoje vamos falar de sono."]


def test_chunk_of_empty_list_is_empty() -> None:
    assert chunk_cues([]) == []


def test_long_text_without_punctuation_breaks_by_length() -> None:
    words = _words(" ".join(["palavra"] * 30), step=0.1)

    cues = chunk_cues(words, max_chars=42, max_lines=1, max_duration_s=60)

    assert len(cues) > 1
    assert all(len(c.text) <= 42 for c in cues)
    assert " ".join(c.text for c in cues).split() == ["palavra"] * 30


def test_chunk_breaks_by_duration() -> None:
    words = _words(" ".join(["a"] * 10), step=1.0)

    cues = chunk_cues(words, max_duration_s=3.5)

    assert all(c.end_s - c.start_s <= 3.5 for c in cues)
    assert len(cues) > 1


def test_cue_spans_first_word_start_to_last_word_end() -> None:
    cues = chunk_cues(_words("Um dois três."))

    assert len(cues) == 1
    assert cues[0].start_s == 0.0
    assert cues[0].end_s == pytest.approx(0.9)


def test_short_orphan_word_joins_previous_cue() -> None:
    words = [WordSpan("Isto", 0.0, 0.5), WordSpan("é", 0.5, 0.8), WordSpan("fim.", 0.8, 1.2)]
    words += [WordSpan("Sim!", 1.2, 1.5)]

    cues = chunk_cues(words)

    assert [c.text for c in cues] == ["Isto é fim. Sim!"]


def test_cues_stay_inside_the_scene_span() -> None:
    words = _words("Uma frase curta. Outra frase bem maior que a primeira, com mais palavras.")
    cues = chunk_cues(words)
    duration = words[-1].end_s

    assert all(0.0 <= c.start_s < c.end_s <= duration for c in cues)


def test_write_ass_matches_golden_file() -> None:
    cues = [Cue(0.0, 2.1, "Olá, tudo bem com você?"), Cue(2.1, 4.0, "Linha um\nLinha dois")]

    text = write_ass(cues, RenderProfile(width=1280, height=720))

    assert text == GOLDEN.read_text(encoding="utf-8")


def test_write_ass_escapes_braces_backslashes_and_newlines() -> None:
    text = write_ass([Cue(0.0, 1.0, "a{b}\\c\nd")], RenderProfile())

    assert r"a\{b\}\\c\Nd" in text.splitlines()[-1]


def test_write_ass_uses_profile_resolution_and_scaled_font() -> None:
    text = write_ass([Cue(0.0, 1.0, "x")], RenderProfile(width=1920, height=1080))

    assert "PlayResX: 1920" in text
    assert "PlayResY: 1080" in text
    assert ",63," in text  # 0,058 x 1080 ≈ 63

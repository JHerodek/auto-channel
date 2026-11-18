"""Nomes seguros no Windows e texto de `metadados.txt` (F1-T25)."""

import pytest

from autochannel.pipeline.export import build_metadata_text, safe_name


def test_spec_example_drops_colon_quotes_and_question_mark() -> None:
    assert safe_name('Como dormir: guia "completo"?') == "Como dormir guia completo"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("CON", "_CON"),
        ("nul.txt", "_nul.txt"),
        ("COM1", "_COM1"),
        ("LPT9", "_LPT9"),
        ("   ", "sem titulo"),
        ("Título final...  ", "Título final"),
        ("Café e sono ☕", "Café e sono ☕"),
        ("a\x00b\x07c", "abc"),
        ("x" * 200, "x" * 80),
        ("path/to\\file|name", "pathtofilename"),
    ],
)
def test_safe_name_table(text: str, expected: str) -> None:
    assert safe_name(text) == expected


def test_metadata_text_is_in_portuguese_with_all_sections() -> None:
    text = build_metadata_text(
        title="Como dormir melhor",
        description="Texto",
        tags=["sono", "descanso"],
        hashtags=["#sono"],
        synthetic=True,
        made_for_kids=False,
    )

    assert text.startswith("TÍTULO\nComo dormir melhor\n")
    assert "TAGS\nsono, descanso" in text
    assert "HASHTAGS\n#sono" in text
    assert "CONFORMIDADE\nConteúdo sintético: sim · Para crianças: não" in text

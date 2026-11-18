from autochannel.providers.align.text import normalize_token, tokenize


def test_normalize_token_removes_case_accents_and_punctuation() -> None:
    assert normalize_token("Atenção,") == "atencao"


def test_normalize_token_keeps_digits() -> None:
    assert normalize_token("2026!") == "2026"


def test_tokenize_keeps_original_spelling() -> None:
    assert tokenize("Olá,  tudo bem?") == ["Olá,", "tudo", "bem?"]

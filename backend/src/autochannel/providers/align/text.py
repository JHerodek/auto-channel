"""Normalização de tokens para comparar o roteiro com a transcrição."""

import re
import unicodedata

_PUNCTUATION = re.compile(r"[^\w]", re.UNICODE)


def normalize_token(word: str) -> str:
    """Minúsculas, sem acentos e sem pontuação: 'Atenção,' vira 'atencao'."""
    decomposed = unicodedata.normalize("NFKD", word.lower())
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _PUNCTUATION.sub("", without_accents)


def tokenize(text: str) -> list[str]:
    """Palavras do texto por espaço, preservando a grafia original (para a legenda)."""
    return text.split()

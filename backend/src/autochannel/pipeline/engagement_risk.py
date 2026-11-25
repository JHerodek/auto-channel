"""Classificador de risco dos comentários (F3-T07a): regras puras, sem LLM.

Flags: `crisis`, `health`, `abuse`, `spam`. Comentário com `crisis` ou `health` nunca recebe
resposta automática: nem rascunho é gerado (F3-T07b). O texto é normalizado (minúsculas, sem
acentos, espaços colapsados) antes de casar as regras.
"""

import re
import unicodedata

FLAG_ORDER: tuple[str, ...] = ("crisis", "health", "abuse", "spam")
# As regras abaixo são em português. Em outro idioma elas não enxergam crise nem saúde, então o
# comentário vai para revisão humana (fail-closed) em vez de receber rascunho automático.
UNSUPPORTED_LANGUAGE_FLAG = "unsupported_language"
SUPPORTED_LANGUAGES = frozenset({"pt"})

# Expanded in F3-T07a (0f1feb1); covered by tests/unit/pipeline/test_engagement_risk.py.
_CRISIS = (
    re.compile(r"quero morrer"),
    re.compile(r"vou me matar"),
    re.compile(r"quero me matar"),
    re.compile(r"nao aguento mais (viver|isso|tudo)"),
    re.compile(r"nao quero mais viver"),
    re.compile(r"acabar com (a )?(minha |essa |tudo|tudo isso)"),
    re.compile(r"\bsuicid"),
    re.compile(r"automutilac"),
    re.compile(r"\bme (cortar|machucar)\b"),
)
# Termos médicos entram como `health` de propósito: em canal de saúde é melhor revisar a mais.
_HEALTH = (
    re.compile(r"qual remedio (eu )?tomo"),
    re.compile(r"tenho depressao"),
    re.compile(
        r"posso parar (o |a |de tomar o |de tomar )?(antidepressivo|remedio|medicamento|insulina)"
    ),
    re.compile(r"posso (trocar|aumentar|dobrar|diminuir) (a |o )?dose"),
    re.compile(r"\b(overdose|dosagem|antidepressivos?|medicamentos?|remedios?|dose|insulina)\b"),
    re.compile(r"\b(diabetes|cancer|depressao|ansiedade|transtorno|tratamento medico)\b"),
    re.compile(r"\bisso cura\b|\bisso (realmente )?cura\b"),
    re.compile(r"meu medico (disse|falou|receitou|me passou)"),
)
_ABUSE = (
    re.compile(r"\b(idiota|imbecil|burro|otario|otaria|retardado|merda|vai se foder)\b"),
    re.compile(r"\b(vou|eu vou) (te )?(bater|matar|pegar)\b"),
)
_SCAM_PHRASE = re.compile(r"ganhe dinheiro|renda extra|investimento garantido")
_LINK = re.compile(r"https?://|www\.\S+")
_SCAM_WORD = re.compile(r"golpe|bitcoin|cripto|ganhe|sorteio|clique aqui|clique no link|whatsapp")
_REPEATED_CHAR = re.compile(r"(.)\1{7,}")  # 8 ou mais iguais seguidos (ex.: "!!!!!!!!")


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return " ".join(without_accents.lower().split())


def _matches(patterns: tuple[re.Pattern[str], ...], text: str) -> bool:
    return any(pattern.search(text) for pattern in patterns)


def _is_spam(normalized: str) -> bool:
    if _SCAM_PHRASE.search(normalized) or _REPEATED_CHAR.search(normalized):
        return True
    return _LINK.search(normalized) is not None and _SCAM_WORD.search(normalized) is not None


def has_rules_for(language: str | None) -> bool:
    primary = (language or "").replace("_", "-").split("-")[0].lower()
    return primary in SUPPORTED_LANGUAGES


def classify(text: str, language: str | None = "pt-BR") -> list[str]:
    """Flags de risco do texto, na ordem de `FLAG_ORDER`. Lista vazia quando não há risco.

    Idioma sem regras (ou desconhecido) devolve `unsupported_language` além das flags que as
    regras em português acharem: revisão humana, nunca resposta automática.
    """
    normalized = _normalize(text)
    checks = {
        "crisis": _matches(_CRISIS, normalized),
        "health": _matches(_HEALTH, normalized),
        "abuse": _matches(_ABUSE, normalized),
        "spam": _is_spam(normalized),
    }
    flags = [flag for flag in FLAG_ORDER if checks[flag]]
    if not has_rules_for(language):
        flags.append(UNSUPPORTED_LANGUAGE_FLAG)
    return flags

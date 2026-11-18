"""Limites de metadados do YouTube (função pura). Devolve os problemas; vazio = válido."""

MAX_TITLE_CHARS = 100
MAX_DESCRIPTION_BYTES = 5000  # medido em UTF-8, não em caracteres
MAX_TAGS_CHARS = 500
MAX_HASHTAGS = 3  # mais de 15 invalidam todas no YouTube; o limite interno é 3


def _tag_cost(tag: str) -> int:
    # Tags com espaço são contadas com as aspas.
    return len(tag) + (2 if " " in tag else 0)


def tags_cost(tags: list[str]) -> int:
    """Caracteres que as tags ocupam no limite do YouTube (para o contador da UI)."""
    return sum(_tag_cost(tag) for tag in tags)


def validate_youtube_seo(
    title: str, description: str, tags: list[str], hashtags: list[str]
) -> list[str]:
    problems: list[str] = []
    if not title.strip():
        problems.append("title_empty")
    elif len(title) > MAX_TITLE_CHARS:
        problems.append("title_too_long")
    if "<" in title or ">" in title:
        problems.append("title_forbidden_chars")
    if len(description.encode("utf-8")) > MAX_DESCRIPTION_BYTES:
        problems.append("description_too_long")
    if tags_cost(tags) > MAX_TAGS_CHARS:
        problems.append("tags_too_long")
    if len(hashtags) > MAX_HASHTAGS:
        problems.append("too_many_hashtags")
    return problems

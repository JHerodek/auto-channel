"""Limites de metadados por plataforma (funções puras). Devolvem os problemas; vazio = válido.

YouTube tem título, descrição e tags (F1-T21). As demais redes recebem uma **legenda** (campo
`description` do SEO) e hashtags (F5-T02). Os limites das redes sem YouTube são **conservadores**:
valor a reconfirmar na página oficial antes de cada mudança, com a data registrada em
`docs/conformidade/politicas-plataformas.md`.
"""

from dataclasses import dataclass

MAX_TITLE_CHARS = 100
MAX_DESCRIPTION_BYTES = 5000  # medido em UTF-8, não em caracteres
MAX_TAGS_CHARS = 500
MAX_HASHTAGS = 3  # mais de 15 invalidam todas no YouTube; o limite interno é 3

CAPTION_PLATFORMS = ("tiktok", "instagram", "facebook", "x")


@dataclass(frozen=True)
class CaptionLimits:
    max_caption_chars: int
    max_hashtags: int
    verified_on: str  # data da última conferência nas páginas oficiais


CAPTION_LIMITS: dict[str, CaptionLimits] = {
    # TikTok: legenda com hashtags dentro do texto. Valor conservador (SPIKE F5-T04).
    "tiktok": CaptionLimits(max_caption_chars=2200, max_hashtags=10, verified_on="pendente"),
    # Instagram: legenda de até 2200 caracteres e até 30 hashtags.
    "instagram": CaptionLimits(max_caption_chars=2200, max_hashtags=30, verified_on="pendente"),
    # Facebook: sem limite curto relevante; teto interno conservador.
    "facebook": CaptionLimits(max_caption_chars=5000, max_hashtags=10, verified_on="pendente"),
    # X: texto de 280 caracteres (conta gratuita; confirmar o limite do plano, F5-T08).
    "x": CaptionLimits(max_caption_chars=280, max_hashtags=3, verified_on="pendente"),
}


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


def validate_caption(platform: str, caption: str, hashtags: list[str]) -> list[str]:
    """Legenda de uma rede sem YouTube: vazia, longa demais ou com hashtags em excesso."""
    limits = CAPTION_LIMITS.get(platform)
    if limits is None:
        raise ValueError(f"plataforma sem limites de legenda: {platform}")
    problems: list[str] = []
    if not caption.strip():
        problems.append("caption_empty")
    elif len(caption) > limits.max_caption_chars:
        problems.append("caption_too_long")
    if len(hashtags) > limits.max_hashtags:
        problems.append("too_many_hashtags")
    return problems


def validate_seo(
    platform: str, *, title: str, description: str, tags: list[str], hashtags: list[str]
) -> list[str]:
    """Ponto de entrada por plataforma: YouTube usa as regras completas, as outras, a legenda."""
    if platform == "youtube":
        return validate_youtube_seo(title, description, tags, hashtags)
    return validate_caption(platform, description, hashtags)

"""Limites de metadados por plataforma (funções puras). Devolvem os problemas; vazio = válido.

YouTube: valores da F1-T21. As demais plataformas usam os valores iniciais da ficha F5-T02, que
**não foram reconfirmados** nas páginas oficiais nesta versão (ver
`docs/conformidade/politicas-plataformas.md`). Onde a ficha não trouxe número, o limite é `None`
(sem regra) e o item fica pendente de verificação.
"""

from dataclasses import dataclass

YOUTUBE = "youtube"
MAX_TITLE_CHARS = 100
MAX_DESCRIPTION_BYTES = 5000  # medido em UTF-8, não em caracteres
MAX_TAGS_CHARS = 500
MAX_HASHTAGS = 3  # mais de 15 invalidam todas no YouTube; o limite interno é 3


@dataclass(frozen=True)
class SeoMeta:
    title: str
    description: str  # no YouTube é a descrição; nas redes sociais é a legenda já montada
    tags: list[str]
    hashtags: list[str]


@dataclass(frozen=True)
class PlatformRules:
    title_required: bool = False
    title_max_chars: int | None = None
    title_forbids_angle_brackets: bool = False
    description_max_bytes: int | None = None
    caption_required: bool = False
    caption_max_chars: int | None = None  # medido em caracteres sobre a descrição montada
    tags_max_chars: int | None = None
    hashtags_max: int | None = None


PLATFORM_RULES: dict[str, PlatformRules] = {
    YOUTUBE: PlatformRules(
        title_required=True,
        title_max_chars=MAX_TITLE_CHARS,
        title_forbids_angle_brackets=True,
        description_max_bytes=MAX_DESCRIPTION_BYTES,
        tags_max_chars=MAX_TAGS_CHARS,
        hashtags_max=MAX_HASHTAGS,
    ),
    # Legenda do TikTok: limite de caracteres não reconfirmado; sem regra até a verificação.
    "tiktok": PlatformRules(caption_required=True),
    # Valores da ficha (2200 caracteres, até 30 hashtags); não reconfirmados.
    "instagram": PlatformRules(caption_required=True, caption_max_chars=2200, hashtags_max=30),
    # Sem limite curto relevante na ficha; limite de hashtags não definido.
    "facebook": PlatformRules(caption_required=True),
    # Conta gratuita; confirmar o limite do plano antes de liberar.
    "x": PlatformRules(caption_required=True, caption_max_chars=280),
}


def _tag_cost(tag: str) -> int:
    # Tags com espaço são contadas com as aspas.
    return len(tag) + (2 if " " in tag else 0)


def tags_cost(tags: list[str]) -> int:
    """Caracteres que as tags ocupam no limite do YouTube (para o contador da UI)."""
    return sum(_tag_cost(tag) for tag in tags)


def validate_seo(platform: str, meta: SeoMeta) -> list[str]:
    """Problemas de `meta` nas regras de `platform`. Plataforma sem regra levanta ValueError."""
    rules = PLATFORM_RULES.get(platform)
    if rules is None:
        raise ValueError(f"plataforma sem regras de SEO: {platform}")
    problems: list[str] = []
    if rules.title_required and not meta.title.strip():
        problems.append("title_empty")
    elif rules.title_max_chars is not None and len(meta.title) > rules.title_max_chars:
        problems.append("title_too_long")
    if rules.title_forbids_angle_brackets and ("<" in meta.title or ">" in meta.title):
        problems.append("title_forbidden_chars")
    if rules.description_max_bytes is not None and (
        len(meta.description.encode("utf-8")) > rules.description_max_bytes
    ):
        problems.append("description_too_long")
    if rules.caption_required and not meta.description.strip():
        problems.append("caption_empty")
    if rules.caption_max_chars is not None and len(meta.description) > rules.caption_max_chars:
        problems.append("caption_too_long")
    if rules.tags_max_chars is not None and tags_cost(meta.tags) > rules.tags_max_chars:
        problems.append("tags_too_long")
    if rules.hashtags_max is not None and len(meta.hashtags) > rules.hashtags_max:
        problems.append("too_many_hashtags")
    return problems


def validate_youtube_seo(
    title: str, description: str, tags: list[str], hashtags: list[str]
) -> list[str]:
    return validate_seo(YOUTUBE, SeoMeta(title, description, tags, hashtags))

"""Conformidade mínima antes do primeiro upload (função pura, sem I/O).

A função recebe fatos já coletados do banco e devolve o relatório. Cada item tem um código fixo e
uma mensagem em pt-BR que diz a causa e a ação. `blocking` é verdadeiro se algum item é FAIL.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from enum import StrEnum

SIMILAR_THRESHOLD = 0.7
SHINGLE_WORDS = 5
AFFILIATE_DISCLOSURE = "Este vídeo contém links de afiliado"
AFFILIATE_DOMAINS = ("amazon.", "amzn.to", "shopee.", "mercadolivre.", "mercadolibre.", "hotmart.")
DISCLOSURE_WINDOW_CHARS = 300  # ~3 linhas antes da dobra da descrição
_URL = re.compile(r"https?://[^\s)]+", re.IGNORECASE)


def script_similarity(a: str, b: str) -> float:
    """Similaridade de trechos de 5 palavras (0 a 1). Heurística de originalidade (F3-T10)."""
    shingles_a = _shingles(a)
    shingles_b = _shingles(b)
    if not shingles_a or not shingles_b:
        return 0.0
    return SequenceMatcher(None, shingles_a, shingles_b).ratio()


def _shingles(text: str) -> list[str]:
    words = text.lower().split()
    return [" ".join(words[i : i + SHINGLE_WORDS]) for i in range(len(words) - SHINGLE_WORDS + 1)]


def has_affiliate_link(description: str) -> bool:
    return any(
        any(domain in url.lower() for domain in AFFILIATE_DOMAINS)
        for url in _URL.findall(description)
    )


def mentions_link(description: str, urls: Sequence[str]) -> bool:
    """A descrição cita algum dos `urls` (links de monetização ativos do projeto).

    Ignora caixa e a barra final. Cobre afiliados fora da lista fixa `AFFILIATE_DOMAINS`.
    Pendente (conferir online): o campo de "promoção paga" da API do YouTube não é usado.
    """
    text = description.lower()
    return any(
        cleaned and cleaned in text for cleaned in (url.strip().lower().rstrip("/") for url in urls)
    )


def normalize_text(text: str) -> str:
    """Minúsculas e espaços colapsados: o aviso não deixa de valer por caixa ou quebra de linha."""
    return " ".join(text.lower().split())


def disclosed_first(description: str, disclosures: Sequence[str] = ()) -> bool:
    """Todos os avisos de afiliado começam na primeira parte da descrição (antes da dobra).

    `disclosures` são os `disclosure_text` dos links ativos; sem eles vale o aviso padrão.
    A comparação ignora caixa e espaços repetidos.
    """
    required = [normalize_text(item) for item in disclosures if item.strip()]
    required = required or [normalize_text(AFFILIATE_DISCLOSURE)]
    text = normalize_text(description)
    return all(0 <= text.find(item) < DISCLOSURE_WINDOW_CHARS for item in required)


_NC_TOKENS = frozenset({"nc"})


def is_non_commercial(license_text: str, flag: bool = False) -> bool:
    """Licença que proíbe uso comercial: flag explícita da fonte (`non_commercial`) ou texto da
    licença com `NC`, `non-commercial`, `non commercial` ou `noncommercial`."""
    if flag:
        return True
    lowered = license_text.lower()
    tokens = set(re.split(r"[^a-z0-9]+", lowered))
    squashed = re.sub(r"[^a-z]", "", lowered)
    return bool(tokens & _NC_TOKENS) or "noncommercial" in squashed


class CheckStatus(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


PLATFORM_LABELS = {
    "youtube": "YouTube",
    "tiktok": "TikTok",
    "instagram": "Instagram",
    "facebook": "Facebook",
    "x": "X",
}
DEFAULT_PUBLISHING_PLATFORM = "youtube"  # o que `blocking` considera: a única plataforma publicável


@dataclass(frozen=True)
class CheckItem:
    code: str
    status: CheckStatus
    message: str
    platform: str | None = None  # None: vale para todas; senão só bloqueia essa plataforma


@dataclass(frozen=True)
class ComplianceFacts:
    has_ai_scene: bool  # há cena com imagem ou vídeo gerado por IA
    synthetic_content: bool  # o usuário declarou conteúdo sintético
    uses_synthetic_voice: bool  # a narração é sintética (TTS)
    synthetic_reviewed: bool  # o usuário revisou a voz sintética
    kids_answered: bool  # o usuário respondeu se é para crianças
    made_for_kids: bool
    niche_requires_disclaimer: bool
    disclaimer_in_description: bool
    has_attribution_assets: bool
    attribution_in_description: bool
    guardrail_severity: str  # none | warning | blocking
    seo_problems: list[str] = field(default_factory=list)  # YouTube
    # F5-T02: problemas de SEO das outras plataformas, só para as que têm metadados gerados
    seo_problems_by_platform: dict[str, list[str]] = field(default_factory=dict)
    # F3-T10: licença da trilha (asset `music`), originalidade e afiliados (heurísticas)
    music_license: str | None = None  # None: sem trilha; "" : trilha sem licença registrada
    music_attribution_required: bool = False
    music_attribution_in_description: bool = False
    music_non_commercial: bool = False
    similar_to_previous: bool = False  # roteiro parecido com um já publicado do projeto
    stock_only: bool = False  # 100% das cenas são stock sem edição própria
    mass_production: bool = False  # 5 ou mais publicações nas últimas 24 h
    affiliate_link: bool = False  # descrição tem link de afiliado conhecido
    affiliate_disclosed_first: bool = False  # divulgação na primeira parte da descrição


@dataclass(frozen=True)
class ComplianceReport:
    items: list[CheckItem]

    def blocking_for(self, platform: str) -> bool:
        """Bloqueia a publicação em `platform`: itens gerais e os da própria plataforma."""
        return any(
            item.status is CheckStatus.FAIL and item.platform in (None, platform)
            for item in self.items
        )

    @property
    def blocking(self) -> bool:
        return self.blocking_for(DEFAULT_PUBLISHING_PLATFORM)


def evaluate(facts: ComplianceFacts) -> ComplianceReport:
    items: list[CheckItem] = []

    if facts.has_ai_scene and not facts.synthetic_content:
        items.append(
            CheckItem(
                "synthetic_disclosure",
                CheckStatus.FAIL,
                "Há imagens ou vídeos gerados por IA. Marque a divulgação de conteúdo sintético.",
            )
        )
    elif facts.uses_synthetic_voice and not facts.synthetic_reviewed:
        items.append(
            CheckItem(
                "synthetic_disclosure",
                CheckStatus.WARN,
                "A narração é sintética. Confirme a revisão da voz antes de publicar.",
            )
        )
    else:
        items.append(CheckItem("synthetic_disclosure", CheckStatus.OK, "Divulgação em ordem."))

    if not facts.kids_answered:
        items.append(
            CheckItem(
                "made_for_kids",
                CheckStatus.FAIL,
                "Responda se o vídeo é feito para crianças (exigência do YouTube).",
            )
        )
    else:
        items.append(
            CheckItem(
                "made_for_kids",
                CheckStatus.OK,
                "Público infantil: sim." if facts.made_for_kids else "Público infantil: não.",
            )
        )

    if facts.niche_requires_disclaimer and not facts.disclaimer_in_description:
        items.append(
            CheckItem(
                "disclaimer",
                CheckStatus.FAIL,
                "O nicho exige aviso legal na descrição, e ele não está lá.",
            )
        )
    else:
        items.append(CheckItem("disclaimer", CheckStatus.OK, "Aviso legal em ordem."))

    if facts.has_attribution_assets and not facts.attribution_in_description:
        items.append(
            CheckItem(
                "stock_attribution",
                CheckStatus.FAIL,
                "Há vídeos de banco de mídia que exigem crédito, e ele não está na descrição.",
            )
        )
    else:
        items.append(CheckItem("stock_attribution", CheckStatus.OK, "Créditos em ordem."))

    if facts.guardrail_severity == "blocking":
        items.append(
            CheckItem(
                "guardrails",
                CheckStatus.FAIL,
                "O roteiro tem trechos bloqueantes. Corrija-os antes de publicar.",
            )
        )
    elif facts.guardrail_severity == "warning":
        items.append(
            CheckItem(
                "guardrails",
                CheckStatus.WARN,
                "O roteiro tem avisos. Revise o relatório.",
            )
        )
    else:
        items.append(CheckItem("guardrails", CheckStatus.OK, "Roteiro sem alertas."))

    if facts.seo_problems:
        items.append(
            CheckItem(
                "seo_limits",
                CheckStatus.FAIL,
                "Metadados fora dos limites do YouTube: " + ", ".join(facts.seo_problems) + ".",
                platform="youtube",
            )
        )
    else:
        items.append(
            CheckItem(
                "seo_limits",
                CheckStatus.OK,
                "Metadados dentro dos limites.",
                platform="youtube",
            )
        )
    items.extend(_platform_seo_items(facts.seo_problems_by_platform))

    items.extend(_music_items(facts))
    items.extend(_originality_items(facts))
    items.append(_affiliate_item(facts))

    return ComplianceReport(items)


def _platform_seo_items(problems_by_platform: dict[str, list[str]]) -> list[CheckItem]:
    items: list[CheckItem] = []
    for platform, problems in problems_by_platform.items():
        label = PLATFORM_LABELS.get(platform, platform)
        if problems:
            message = f"Metadados fora dos limites do {label}: " + ", ".join(problems) + "."
            status = CheckStatus.FAIL
        else:
            message = f"Metadados dentro dos limites do {label}."
            status = CheckStatus.OK
        items.append(CheckItem("seo_limits", status, message, platform=platform))
    return items


def _music_items(facts: ComplianceFacts) -> list[CheckItem]:
    if facts.music_license is None:
        return []
    if not facts.music_license or facts.music_non_commercial:
        return [
            CheckItem(
                "music_license",
                CheckStatus.FAIL,
                "A trilha não tem licença de uso comercial registrada. Troque a trilha.",
            )
        ]
    if facts.music_attribution_required and not facts.music_attribution_in_description:
        return [
            CheckItem(
                "music_license",
                CheckStatus.WARN,
                "A trilha exige crédito ao autor. Inclua o crédito na descrição.",
            )
        ]
    return [CheckItem("music_license", CheckStatus.OK, "Licença da trilha em ordem.")]


def _originality_items(facts: ComplianceFacts) -> list[CheckItem]:
    """Heurísticas: avisam, nunca garantem a aprovação do YPP (WARN não bloqueia)."""
    items: list[CheckItem] = []
    if facts.similar_to_previous:
        items.append(
            CheckItem(
                "similar_to_previous",
                CheckStatus.WARN,
                "O roteiro é muito parecido com um já publicado. Acrescente um comentário "
                "próprio ou varie a estrutura.",
            )
        )
    else:
        items.append(CheckItem("similar_to_previous", CheckStatus.OK, "Roteiro original."))
    if facts.stock_only:
        items.append(
            CheckItem(
                "stock_only",
                CheckStatus.WARN,
                "Só há clipes de banco de mídia e a narração. Acrescente edição própria "
                "ou material seu.",
            )
        )
    else:
        items.append(CheckItem("stock_only", CheckStatus.OK, "Há material além do stock."))
    if facts.mass_production:
        items.append(
            CheckItem(
                "mass_production",
                CheckStatus.WARN,
                "Muitos vídeos foram publicados em 24 h. Espace as publicações.",
            )
        )
    else:
        items.append(CheckItem("mass_production", CheckStatus.OK, "Ritmo de publicação normal."))
    return items


def _affiliate_item(facts: ComplianceFacts) -> CheckItem:
    if facts.affiliate_link and not facts.affiliate_disclosed_first:
        return CheckItem(
            "affiliate_disclosure",
            CheckStatus.FAIL,
            "A descrição tem link de afiliado sem divulgação na primeira parte. "
            "Inclua o aviso de link de afiliado antes da dobra.",
        )
    if facts.affiliate_link:
        return CheckItem("affiliate_disclosure", CheckStatus.OK, "Divulgação de afiliado em ordem.")
    return CheckItem("affiliate_disclosure", CheckStatus.OK, "Sem links de afiliado.")

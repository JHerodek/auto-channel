"""Conformidade mínima antes do primeiro upload (função pura, sem I/O).

A função recebe fatos já coletados do banco e devolve o relatório. Cada item tem um código fixo e
uma mensagem em pt-BR que diz a causa e a ação. `blocking` é verdadeiro se algum item é FAIL.
"""

from dataclasses import dataclass, field
from enum import StrEnum


class CheckStatus(StrEnum):
    OK = "ok"
    WARN = "warn"
    FAIL = "fail"


@dataclass(frozen=True)
class CheckItem:
    code: str
    status: CheckStatus
    message: str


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
    seo_problems: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ComplianceReport:
    items: list[CheckItem]

    @property
    def blocking(self) -> bool:
        return any(item.status is CheckStatus.FAIL for item in self.items)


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
            )
        )
    else:
        items.append(CheckItem("seo_limits", CheckStatus.OK, "Metadados dentro dos limites."))

    return ComplianceReport(items)

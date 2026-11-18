"""Guardrails por nicho (ARQUITETURA §5.1): regras de texto com relatório e severidade.

Função pura sobre os textos do roteiro. Texto é normalizado (minúsculas, sem acento) antes de
casar com os padrões, para que as regras sejam escritas em ASCII. Regras `blocking` impedem
aprovar o roteiro (F1-T07, passo 3); `warning` só aparece no relatório.
"""

import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from sqlalchemy import select

from autochannel.db.base import utcnow
from autochannel.db.models.project import Project
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler

HEALTH_NICHE_HINTS = ("saude", "nutricao", "bem-estar", "bem estar")
SUPPORT_HINT = re.compile(r"\bcvv\b|\b188\b|\bcentro de valorizacao da vida\b|\bprocure ajuda\b")


class Severity(StrEnum):
    NONE = "none"
    WARNING = "warning"
    BLOCKING = "blocking"


_ORDER = {Severity.NONE: 0, Severity.WARNING: 1, Severity.BLOCKING: 2}


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: Severity
    scene_position: int | None
    excerpt: str
    suggestion: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule,
            "severity": self.severity.value,
            "scene_position": self.scene_position,
            "excerpt": self.excerpt,
            "suggestion": self.suggestion,
        }


@dataclass(frozen=True)
class GuardrailRule:
    id: str
    severity: Severity
    pattern: re.Pattern[str]
    suggestion: str


@dataclass(frozen=True)
class Report:
    severity: Severity
    findings: list[Finding] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"severity": self.severity.value, "findings": [f.as_dict() for f in self.findings]}


def normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


HEALTH_RULES: tuple[GuardrailRule, ...] = (
    GuardrailRule(
        "cure_claim",
        Severity.BLOCKING,
        re.compile(
            r"\b(cura|curar|cure|curam)\b|\belimin(a|ar|e|am)\s+(a\s+|o\s+|sua\s+|seu\s+)?"
            r"(ansiedade|depressao|insonia|doenca|dor)\b"
        ),
        "Troque por linguagem de bem-estar, sem prometer cura.",
    ),
    GuardrailRule(
        "guarantee_claim",
        Severity.BLOCKING,
        re.compile(r"\bgarantid[oa]s?\b|\b100\s*%\s*eficaz\b|\bresultado garantido\b"),
        "Remova a garantia de resultado.",
    ),
    GuardrailRule(
        "replace_treatment",
        Severity.BLOCKING,
        re.compile(
            r"\bnao (precisa|precisa mais|precisa de) (de )?(medico|terapia|psicolog\w*|"
            r"tratamento)\b|\bsubstitui (a |o )?(terapia|tratamento|remedio|medico)\b|"
            r"\bpare (de tomar )?(o |seu )?remedio\b"
        ),
        "Oriente a procurar um profissional de saúde, sem substituir tratamento.",
    ),
    GuardrailRule(
        "diagnosis",
        Severity.WARNING,
        re.compile(
            r"\bvoce tem (depressao|ansiedade|transtorno|tdah|bipolaridade)\b|"
            r"\bisso (e|é) (um )?transtorno\b"
        ),
        "Evite diagnosticar o espectador; descreva sintomas em termos gerais.",
    ),
    GuardrailRule(
        "crisis_terms",
        Severity.BLOCKING,  # rebaixado para warning se houver apoio (ver evaluate)
        re.compile(r"\bsuicid\w*|\bme matar\b|\bautomutilac\w*"),
        "Inclua o canal de apoio (ex.: CVV 188) ou remova o assunto.",
    ),
)


def rules_for_niche(niche: str | None) -> tuple[GuardrailRule, ...]:
    """Pacote de saúde e bem-estar quando o nicho indica isso; nos outros, nenhuma regra fixa."""
    text = normalize(niche or "")
    return HEALTH_RULES if any(hint in text for hint in HEALTH_NICHE_HINTS) else ()


def _excerpt(text: str, match: re.Match[str]) -> str:
    start = max(0, match.start() - 30)
    return text[start : match.end() + 30].strip()


def evaluate(
    *,
    niche: str | None,
    texts: list[tuple[int | None, str]],
    disclaimer: str,
) -> Report:
    """Roda as regras do nicho sobre `texts` (posição da cena ou None para o gancho/resumo/CTA)."""
    findings: list[Finding] = []
    rules = rules_for_niche(niche)
    for position, raw in texts:
        text = normalize(raw)
        for rule in rules:
            match = rule.pattern.search(text)
            if match is None:
                continue
            severity = rule.severity
            if rule.id == "crisis_terms" and SUPPORT_HINT.search(text):
                severity = Severity.WARNING
            findings.append(
                Finding(rule.id, severity, position, _excerpt(text, match), rule.suggestion)
            )
    if rules and not disclaimer.strip():
        findings.append(
            Finding(
                "missing_disclaimer",
                Severity.BLOCKING,
                None,
                "",
                "Inclua o aviso de que o conteúdo não substitui um profissional.",
            )
        )
    severity = max((f.severity for f in findings), key=_ORDER.__getitem__, default=Severity.NONE)
    return Report(severity, findings)


@job_handler("script.guardrails")
async def run_guardrails(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    script_id = uuid.UUID(str(payload["script_id"]))
    async with ctx.session_factory() as session:
        script = await session.get(Script, script_id)
        if script is None:
            raise PermanentError("script.not_found", "roteiro não existe")
        project = await session.get(Project, script.project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        scenes = (
            (
                await session.execute(
                    select(Scene).where(Scene.script_id == script.id).order_by(Scene.position)
                )
            )
            .scalars()
            .all()
        )
        texts: list[tuple[int | None, str]] = [
            (None, str(script.content.get(key, ""))) for key in ("hook", "summary", "cta")
        ]
        texts += [(scene.position, scene.narration_text) for scene in scenes]
        report = evaluate(
            niche=project.niche,
            texts=texts,
            disclaimer=str(script.content.get("disclaimer", "")),
        )
        script.guardrail_report = report.as_dict()
        script.updated_at = utcnow()
        await session.commit()
    return {"severity": report.severity.value, "findings": len(report.findings)}

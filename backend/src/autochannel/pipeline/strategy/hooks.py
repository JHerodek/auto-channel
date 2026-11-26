"""Ganchos e CTAs com desempenho (F4-T06): classificação e média por tipo. Funções puras.

O gancho é a cena `hook` do roteiro e o CTA é a cena `cta`. Cada gancho recebe um tipo por regras
simples (a primeira que bater vale). Desempenho = média de `avg_view_pct` e de retenção em 15 s
entre as publicações do tipo, com `n` amostras; abaixo de `MIN_SAMPLES` o tipo fica "poucos dados".
"""

import re
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.scene import Scene
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.pipeline.insights import REPORT_KIND

HookType = Literal["question", "statistic", "story", "claim"]
HOOK_TYPES: tuple[HookType, ...] = ("question", "statistic", "story", "claim")

_PERCENT = re.compile(r"\d+(?:[.,]\d+)?\s*%")
_PEOPLE = re.compile(r"\b\d+\s+(?:mil\s+)?pessoas\b", re.IGNORECASE)  # exige número antes
_QUESTION_OPENERS = ("você sabia",)
_STORY_OPENERS = ("imagine", "era uma vez")


def classify_hook(text: str) -> HookType:
    """Tipo do gancho: pergunta, estatística, história ou afirmação (o resto)."""
    stripped = text.strip()
    folded = stripped.casefold()
    if stripped.endswith("?") or folded.startswith(_QUESTION_OPENERS):
        return "question"
    if _PERCENT.search(stripped) or _PEOPLE.search(stripped):
        return "statistic"
    if folded.startswith(_STORY_OPENERS):
        return "story"
    return "claim"


MIN_SAMPLES = 3
RETENTION_POINT_S = 15.0
TOP_EXAMPLES = 5


@dataclass(frozen=True)
class HookSample:
    text: str
    avg_view_pct: float  # fração 0..1, como o analytics_read (formatada em percentual na UI)
    retention_15s: float | None  # retenção aos 15 s da curva; None sem curva ou vídeo curto


@dataclass(frozen=True)
class TypeStats:
    hook_type: HookType
    sample_size: int
    enough_data: bool
    mean_avg_view_pct: float | None  # None quando n < MIN_SAMPLES ("poucos dados")
    mean_retention_15s: float | None


def retention_at_seconds(curve: list[float], duration_s: float, seconds: float) -> float | None:
    """Retenção no ponto de `seconds` da curva (razão = segundos / duração).

    Vídeo que não passa de `seconds` não tem esse ponto: devolve None.
    """
    if not curve or duration_s <= 0 or seconds >= duration_s:
        return None
    index = round((seconds / duration_s) * len(curve)) - 1
    return curve[min(max(index, 0), len(curve) - 1)]


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def type_stats(samples: list[HookSample]) -> list[TypeStats]:
    """Um item por tipo, sempre na ordem de HOOK_TYPES. Médias só com n >= MIN_SAMPLES."""
    stats: list[TypeStats] = []
    for hook_type in HOOK_TYPES:
        group = [sample for sample in samples if classify_hook(sample.text) == hook_type]
        enough = len(group) >= MIN_SAMPLES
        retention = [s.retention_15s for s in group if s.retention_15s is not None]
        stats.append(
            TypeStats(
                hook_type=hook_type,
                sample_size=len(group),
                enough_data=enough,
                mean_avg_view_pct=_mean([s.avg_view_pct for s in group]) if enough else None,
                mean_retention_15s=_mean(retention) if enough else None,
            )
        )
    return stats


def top_examples(samples: list[HookSample], limit: int = TOP_EXAMPLES) -> list[HookSample]:
    """Os ganchos reais com maior `avg_view_pct` (empate: texto, para ordem estável)."""
    return sorted(samples, key=lambda s: (-s.avg_view_pct, s.text))[:limit]


HOOK_LABELS: dict[str, str] = {
    "question": "pergunta",
    "statistic": "estatística",
    "story": "história",
    "claim": "afirmação",
}
DIRECTIVE_PERIOD = "hooks"


def directive_instruction(hook_type: HookType) -> str:
    """Instrução que vai para "Diretrizes aprendidas" do roteiro longo (pt-BR)."""
    return f"Prefira ganchos do tipo {HOOK_LABELS[hook_type]}"


async def load_samples(session: AsyncSession, project_id: uuid.UUID) -> list[HookSample]:
    """Um gancho por publicação longa com snapshot D+7 e cena `hook` no roteiro atual."""
    rows = (
        await session.execute(
            select(
                Publication.production_id,
                AnalyticsSnapshot.avg_view_pct,
                AnalyticsSnapshot.retention_curve,
            )
            .join(
                AnalyticsSnapshot,
                and_(
                    AnalyticsSnapshot.publication_id == Publication.id,
                    AnalyticsSnapshot.window == "d7",
                ),
            )
            .where(
                Publication.project_id == project_id,
                Publication.platform == "youtube",
                Publication.format == "long",
                Publication.published_at.is_not(None),
            )
        )
    ).all()
    if not rows:
        return []
    production_ids = {row.production_id for row in rows}
    productions = (
        await session.execute(
            select(Production.id, Production.current_script_id).where(
                Production.id.in_(production_ids), Production.project_id == project_id
            )
        )
    ).all()
    script_of = {row.id: row.current_script_id for row in productions}
    script_ids = {sid for sid in script_of.values() if sid is not None}
    hook_scenes = (
        await session.execute(
            select(Scene.script_id, Scene.narration_text)
            .where(
                Scene.script_id.in_(script_ids),
                Scene.project_id == project_id,
                Scene.section == "hook",
            )
            .order_by(Scene.position)
        )
    ).all()
    hook_of: dict[uuid.UUID, str] = {}
    for script_id, text in hook_scenes:
        hook_of.setdefault(script_id, text)
    duration_of = await _latest_durations(session, project_id, production_ids)

    # Uma amostra por produção: a mesma produção publicada em várias contas (ou formatos de
    # conta) não conta várias vezes; as métricas viram a média das publicações dela.
    by_production: dict[uuid.UUID, list[Any]] = {}
    for row in rows:
        by_production.setdefault(row.production_id, []).append(row)

    samples: list[HookSample] = []
    for production_id, group in by_production.items():
        linked_script = script_of.get(production_id)
        hook_text = hook_of.get(linked_script) if linked_script is not None else None
        if not hook_text or not hook_text.strip():
            continue
        duration = duration_of.get(production_id, 0.0)
        retention = [
            value
            for row in group
            if (
                value := retention_at_seconds(
                    [float(v) for v in (row.retention_curve or [])], duration, RETENTION_POINT_S
                )
            )
            is not None
        ]
        samples.append(
            HookSample(
                text=hook_text.strip(),
                avg_view_pct=sum(float(row.avg_view_pct) for row in group) / len(group),
                retention_15s=_mean(retention),
            )
        )
    return samples


async def _latest_durations(
    session: AsyncSession, project_id: uuid.UUID, production_ids: set[uuid.UUID]
) -> dict[uuid.UUID, float]:
    """Duração do áudio mestre mais recente de cada produção (0 quando não há)."""
    rows = (
        await session.execute(
            select(AudioMaster.production_id, AudioMaster.duration_s, AudioMaster.created_at)
            .where(
                AudioMaster.production_id.in_(production_ids),
                AudioMaster.project_id == project_id,
            )
            .order_by(AudioMaster.created_at)
        )
    ).all()
    durations: dict[uuid.UUID, float] = {}
    for production_id, duration_s, _created in rows:
        durations[production_id] = float(duration_s)  # a última linha de cada produção vence
    return durations


def directive_report(
    project_id: uuid.UUID, hook_type: HookType, sample_size: int, now: datetime
) -> StrategyReport:
    """Relatório `retention_insights` com um único item, para `apply_insight` usar como diretriz."""
    label = HOOK_LABELS[hook_type]
    item: dict[str, Any] = {
        "id": str(uuid.uuid4()),
        "finding": f"Ganchos do tipo {label} foram escolhidos como diretriz do projeto.",
        "evidence": [f"{sample_size} vídeos com gancho do tipo {label}"],
        "recommendation": f"Use ganchos do tipo {label} no início do roteiro.",
        "prompt_instruction": directive_instruction(hook_type),
        "applied": False,
    }
    return StrategyReport(
        id=uuid.uuid4(),
        project_id=project_id,
        kind=REPORT_KIND,
        period=DIRECTIVE_PERIOD,
        content={"insights": [item]},
        model="",
        applied=False,
        created_at=now,
        updated_at=now,
    )

"""Leitura do analytics para as telas (F4-T02a): resumos, séries e tabela por publicação.

Cada publicação conta uma vez, pelo snapshot mais recente dela (a janela mais completa até agora).
O período filtra pela data de publicação. As funções de cálculo são puras; só `latest_snapshots`
fala com o banco.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Literal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.publication import Publication
from autochannel.db.models.scene import Scene
from autochannel.pipeline import retention as curve_math
from autochannel.pipeline.analytics_schedule import as_utc
from autochannel.pipeline.retention import SceneDrop

SeriesMetric = Literal["views", "watch_time_min", "subs_gained"]
SortKey = Literal["views", "avg_view_pct", "ctr"]


@dataclass(frozen=True)
class Row:
    publication_id: uuid.UUID
    production_id: uuid.UUID
    title_hint: str  # id externo do vídeo; o título vem do SEO quando existir
    published_at: datetime
    snapshot: AnalyticsSnapshot


def pct_delta(current: float, previous: float) -> float | None:
    """Variação percentual com uma casa. Sem base (anterior zero) → `None`."""
    if previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


def weighted_avg(pairs: list[tuple[float, float]]) -> float:
    """Média ponderada `(valor, peso)`. Sem peso total → 0."""
    total = sum(weight for _, weight in pairs)
    if total == 0:
        return 0.0
    return sum(value * weight for value, weight in pairs) / total


def period_bounds(start: date, end: date) -> tuple[datetime, datetime]:
    """Período [start, end] inclusivo, em UTC, como intervalo meio-aberto."""
    lower = datetime.combine(start, time.min, tzinfo=UTC)
    upper = datetime.combine(end + timedelta(days=1), time.min, tzinfo=UTC)
    return lower, upper


def previous_period(start: date, end: date) -> tuple[date, date]:
    """Período anterior de mesmo tamanho, encostado no atual."""
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)


def summarize(rows: list[Row]) -> dict[str, float]:
    views = sum(row.snapshot.views for row in rows)
    return {
        "views": float(views),
        "watch_time_min": sum(row.snapshot.watch_time_min for row in rows),
        "avg_view_pct": weighted_avg(
            [(row.snapshot.avg_view_pct, float(row.snapshot.views)) for row in rows]
        ),
        "subs_gained": float(sum(row.snapshot.subs_gained for row in rows)),
        "ctr": weighted_avg([(row.snapshot.ctr, float(row.snapshot.impressions)) for row in rows]),
    }


def latest_per_publication(rows: list[Row]) -> list[Row]:
    """Mantém só o snapshot mais recente de cada publicação (pela data de captura)."""
    best: dict[uuid.UUID, Row] = {}
    for row in rows:
        current = best.get(row.publication_id)
        if current is None or as_utc(row.snapshot.captured_at) > as_utc(
            current.snapshot.captured_at
        ):
            best[row.publication_id] = row
    return list(best.values())


def series_by_day(rows: list[Row], metric: SeriesMetric) -> list[tuple[date, float]]:
    """Soma do métrica por dia de publicação, em ordem de data."""
    totals: dict[date, float] = {}
    for row in rows:
        day = as_utc(row.published_at).date()
        value = float(getattr(row.snapshot, metric))
        totals[day] = totals.get(day, 0.0) + value
    return sorted(totals.items())


def sort_rows(rows: list[Row], key: SortKey) -> list[Row]:
    """Ordena do maior para o menor."""
    return sorted(rows, key=lambda row: float(getattr(row.snapshot, key)), reverse=True)


async def latest_snapshots(
    session: AsyncSession, project_id: uuid.UUID, start: date, end: date
) -> list[Row]:
    lower, upper = period_bounds(start, end)
    result = await session.execute(
        select(AnalyticsSnapshot, Publication)
        .join(Publication, Publication.id == AnalyticsSnapshot.publication_id)
        .where(
            AnalyticsSnapshot.project_id == project_id,
            Publication.published_at >= lower,
            Publication.published_at < upper,
        )
    )
    rows = [
        Row(
            publication_id=publication.id,
            production_id=publication.production_id,
            title_hint=publication.external_id or "",
            published_at=publication.published_at or lower,
            snapshot=snapshot,
        )
        for snapshot, publication in result.all()
    ]
    return latest_per_publication(rows)


async def retention_drops(
    session: AsyncSession, production_id: uuid.UUID, curve: list[float]
) -> tuple[float, list[SceneDrop], dict[str, str]]:
    """Quedas por cena da curva, com a duração e a narração de cada cena (do áudio mestre).

    Sem áudio mestre (ou sem cenas medidas), devolve listas vazias.
    """
    audio = await session.scalar(
        select(AudioMaster)
        .where(AudioMaster.production_id == production_id)
        .order_by(AudioMaster.created_at.desc())
        .limit(1)
    )
    if audio is None or not audio.scene_boundaries or not curve:
        return 0.0, [], {}
    markers = curve_math.scene_markers(audio.scene_boundaries, audio.duration_s)
    drops = curve_math.drop_per_scene(curve, markers)
    ids = [uuid.UUID(m.scene_id) for m in markers if _is_uuid(m.scene_id)]
    narration: dict[str, str] = {}
    if ids:
        for scene in await session.scalars(select(Scene).where(Scene.id.in_(ids))):
            narration[str(scene.id)] = scene.narration_text
    return float(audio.duration_s), drops, narration


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True

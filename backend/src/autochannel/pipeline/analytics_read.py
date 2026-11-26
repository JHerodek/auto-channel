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
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.domain.timezones import local_date, safe_zone
from autochannel.pipeline.analytics_schedule import as_utc

# Janela fixa das somas, deltas e séries: todo vídeo entra com o snapshot d7 (comparável). Quem
# ainda não tem d7 entra com o snapshot mais recente e é contado em `fallback_count`.
SUMMARY_WINDOW = "d7"
SeriesMetric = Literal["views", "watch_time_min", "subs_gained"]
SortKey = Literal["views", "avg_view_pct", "ctr"]


@dataclass(frozen=True)
class Row:
    publication_id: uuid.UUID
    production_id: uuid.UUID
    title_hint: str  # id externo do vídeo (apoio)
    published_at: datetime
    snapshot: AnalyticsSnapshot
    title: str = ""  # título de trabalho da produção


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


def period_bounds(start: date, end: date, tz: str | None = None) -> tuple[datetime, datetime]:
    """Período [start, end] inclusivo como intervalo meio-aberto, em UTC.

    Os dias são os do fuso `tz` (o do projeto); sem `tz`, os dias UTC."""
    zone = safe_zone(tz) if tz else UTC
    lower = datetime.combine(start, time.min, tzinfo=zone).astimezone(UTC)
    upper = datetime.combine(end + timedelta(days=1), time.min, tzinfo=zone).astimezone(UTC)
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


def latest_per_publication(rows: list[Row], window: str | None = None) -> list[Row]:
    """Um snapshot por publicação.

    Sem `window`: o mais recente (pela data de captura), que mistura d1/d7/d28 entre vídeos.
    Com `window`: o snapshot dessa janela, para comparar vídeos na mesma base; a publicação que
    ainda não tem a janela cai no snapshot mais recente dela (fallback, ver `fallback_count`)."""
    best: dict[uuid.UUID, Row] = {}
    for row in rows:
        current = best.get(row.publication_id)
        if current is None or _prefer(row, current, window):
            best[row.publication_id] = row
    return list(best.values())


def _prefer(candidate: Row, current: Row, window: str | None) -> bool:
    if window is not None:
        candidate_hit = candidate.snapshot.window == window
        current_hit = current.snapshot.window == window
        if candidate_hit != current_hit:
            return candidate_hit
    return as_utc(candidate.snapshot.captured_at) > as_utc(current.snapshot.captured_at)


def fallback_count(rows: list[Row], window: str) -> int:
    """Quantas publicações entraram com outra janela por não terem a `window` ainda."""
    return sum(1 for row in rows if row.snapshot.window != window)


def series_by_day(
    rows: list[Row], metric: SeriesMetric, tz: str | None = None
) -> list[tuple[date, float]]:
    """Soma da métrica por dia de publicação (no fuso `tz`, padrão UTC), em ordem de data."""
    totals: dict[date, float] = {}
    for row in rows:
        day = local_date(row.published_at, tz) if tz else as_utc(row.published_at).date()
        value = float(getattr(row.snapshot, metric))
        totals[day] = totals.get(day, 0.0) + value
    return sorted(totals.items())


def sort_rows(rows: list[Row], key: SortKey) -> list[Row]:
    """Ordena do maior para o menor."""
    return sorted(rows, key=lambda row: float(getattr(row.snapshot, key)), reverse=True)


async def latest_snapshots(
    session: AsyncSession,
    project_id: uuid.UUID,
    start: date,
    end: date,
    *,
    tz: str | None = None,
    window: str | None = None,
) -> list[Row]:
    lower, upper = period_bounds(start, end, tz)
    result = await session.execute(
        select(AnalyticsSnapshot, Publication, Production.working_title)
        .join(Publication, Publication.id == AnalyticsSnapshot.publication_id)
        .join(Production, Production.id == Publication.production_id)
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
            title=working_title or "",
        )
        for snapshot, publication, working_title in result.all()
    ]
    return latest_per_publication(rows, window)

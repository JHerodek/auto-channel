"""Leitura do Analytics (F4-T02a e F4-T02b). Só lê snapshots gravados pela coleta (F4-T01).

Períodos são datas UTC (`from`/`to`, inclusivas). Cada publicação conta pela sua data de
publicação e usa o snapshot mais maduro (d28 > d7 > d1). Os deltas comparam com o período
anterior de mesmo tamanho. Sem snapshots, as rotas devolvem zeros ou listas vazias; a UI mostra
o estado vazio.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.api.productions.common import get_production_or_404
from autochannel.db.models.analytics_snapshot import FIXED_WINDOWS, AnalyticsSnapshot
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.scene import Scene
from autochannel.domain.errors import DomainError
from autochannel.pipeline.analytics import published_at_of
from autochannel.pipeline.retention import drop_per_scene, scene_markers

# TODO(F4-T14): atualizar o capítulo do manual de Analytics (período, deltas e retenção).
router = APIRouter(prefix="/projects/{project_id}/analytics", tags=["analytics"])
production_router = APIRouter(
    prefix="/projects/{project_id}/productions/{production_id}/analytics", tags=["analytics"]
)

WINDOW_RANK = {"d1": 1, "d7": 2, "d28": 3}
MAX_RANGE_DAYS = 366
DEFAULT_RANGE_DAYS = 28


class PeriodOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    from_: date = Field(alias="from")
    to: date


class SummaryOut(BaseModel):
    period: PeriodOut
    publications: int
    views: int
    watch_time_min: int
    avg_view_pct: float
    subs_gained: int
    ctr: float | None
    # Variação em % contra o período anterior de mesmo tamanho; None sem base de comparação.
    deltas: dict[str, float | None]


class SeriesPointOut(BaseModel):
    date: date
    value: float


class PublicationOut(BaseModel):
    publication_id: uuid.UUID
    production_id: uuid.UUID
    title: str
    published_at: datetime
    window: str
    views: int
    watch_time_min: int
    avg_view_pct: float
    subs_gained: int
    impressions: int | None
    ctr: float | None


class PublicationsPageOut(BaseModel):
    items: list[PublicationOut]
    total: int
    limit: int
    offset: int


class MarkerOut(BaseModel):
    scene_id: str
    index: int  # Cena N, a partir de 1, na ordem da narração
    start_s: float
    start_ratio: float
    narration_text: str


class DropOut(BaseModel):
    scene_id: str
    index: int
    start_ratio: float
    retention_at_start: float
    retention_at_end: float
    drop: float


class RetentionOut(BaseModel):
    duration_s: float
    curve: list[list[float]]  # pares (razão do tempo, retenção)
    markers: list[MarkerOut]
    drops: list[DropOut]


@dataclass(frozen=True)
class Row:
    publication_id: uuid.UUID
    production_id: uuid.UUID
    title: str
    published_at: datetime
    day: date
    snapshot: AnalyticsSnapshot


@dataclass(frozen=True)
class Totals:
    publications: int
    views: int
    watch_time_min: int
    avg_view_pct: float
    subs_gained: int
    ctr: float | None


def _today() -> date:
    return datetime.now(UTC).date()


def _period(from_: date | None, to: date | None) -> tuple[date, date]:
    end = to or _today()
    start = from_ or end - timedelta(days=DEFAULT_RANGE_DAYS - 1)
    if start > end:
        raise DomainError(
            code="analytics.range_invalid",
            title="Período inválido: a data inicial é depois da final",
            status=422,
        )
    if (end - start).days + 1 > MAX_RANGE_DAYS:
        raise DomainError(
            code="analytics.range_too_long",
            title="Período longo demais (máximo de 1 ano)",
            status=422,
        )
    return start, end


def _previous(start: date, end: date) -> tuple[date, date]:
    length = (end - start).days + 1
    previous_end = start - timedelta(days=1)
    return previous_end - timedelta(days=length - 1), previous_end


async def _rows(session: SessionDep, project_id: uuid.UUID) -> list[Row]:
    """Uma linha por publicação, com a data e o snapshot mais maduro. Sem snapshot, fica fora."""
    publications = (
        await session.execute(
            select(Publication, Production.working_title)
            .join(Production, Production.id == Publication.production_id)
            .where(Publication.project_id == project_id)
        )
    ).all()
    snapshots = (
        await session.scalars(
            select(AnalyticsSnapshot).where(
                AnalyticsSnapshot.project_id == project_id,
                AnalyticsSnapshot.window.in_(FIXED_WINDOWS),
            )
        )
    ).all()
    best: dict[uuid.UUID, AnalyticsSnapshot] = {}
    for snapshot in snapshots:
        current = best.get(snapshot.publication_id)
        if current is None or WINDOW_RANK[snapshot.window] > WINDOW_RANK[current.window]:
            best[snapshot.publication_id] = snapshot
    rows: list[Row] = []
    for publication, title in publications:
        latest = best.get(publication.id)
        published = published_at_of(publication)
        if latest is None or published is None:
            continue
        rows.append(
            Row(
                publication_id=publication.id,
                production_id=publication.production_id,
                title=title,
                published_at=published,
                day=published.astimezone(UTC).date(),
                snapshot=latest,
            )
        )
    return rows


def _in(rows: list[Row], start: date, end: date) -> list[Row]:
    return [row for row in rows if start <= row.day <= end]


def _totals(rows: list[Row]) -> Totals:
    views = sum(row.snapshot.views for row in rows)
    weighted_pct = sum(row.snapshot.avg_view_pct * row.snapshot.views for row in rows)
    with_ctr = [
        row.snapshot for row in rows if row.snapshot.ctr is not None and row.snapshot.impressions
    ]
    impressions = sum(snap.impressions or 0 for snap in with_ctr)
    ctr = (
        sum((snap.ctr or 0.0) * (snap.impressions or 0) for snap in with_ctr) / impressions
        if impressions
        else None
    )
    return Totals(
        publications=len(rows),
        views=views,
        watch_time_min=sum(row.snapshot.watch_time_min for row in rows),
        avg_view_pct=round(weighted_pct / views, 2) if views else 0.0,
        subs_gained=sum(row.snapshot.subs_gained for row in rows),
        ctr=round(ctr, 4) if ctr is not None else None,
    )


def _delta(current: float | None, previous: float | None) -> float | None:
    """Variação percentual com uma casa decimal; None quando o anterior é zero ou ausente."""
    if current is None or previous is None or previous == 0:
        return None
    return round((current - previous) / previous * 100, 1)


@router.get("/summary", response_model=SummaryOut)
async def summary(
    session: SessionDep,
    context: ProjectContextDep,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> SummaryOut:
    start, end = _period(from_, to)
    rows = await _rows(session, context.project_id)
    now = _totals(_in(rows, start, end))
    prev_start, prev_end = _previous(start, end)
    before = _totals(_in(rows, prev_start, prev_end))
    return SummaryOut(
        period=PeriodOut.model_validate({"from": start, "to": end}),
        publications=now.publications,
        views=now.views,
        watch_time_min=now.watch_time_min,
        avg_view_pct=now.avg_view_pct,
        subs_gained=now.subs_gained,
        ctr=now.ctr,
        deltas={
            "views_pct": _delta(now.views, before.views),
            "watch_time_min_pct": _delta(now.watch_time_min, before.watch_time_min),
            "subs_gained_pct": _delta(now.subs_gained, before.subs_gained),
            "avg_view_pct_pct": _delta(now.avg_view_pct, before.avg_view_pct),
            "ctr_pct": _delta(now.ctr, before.ctr),
        },
    )


@router.get("/series", response_model=list[SeriesPointOut])
async def series(
    session: SessionDep,
    context: ProjectContextDep,
    metric: Literal["views", "watch_time_min", "subs_gained"] = "views",
    granularity: Literal["day"] = "day",
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
) -> list[SeriesPointOut]:
    """Um ponto por dia: soma da métrica dos vídeos publicados naquele dia (zero se não houver)."""
    if granularity != "day":  # o contrato só aceita `day`; a validação do Literal já cobre
        raise DomainError(
            code="analytics.granularity", title="Granularidade desconhecida", status=422
        )
    start, end = _period(from_, to)
    rows = _in(await _rows(session, context.project_id), start, end)
    per_day: dict[date, float] = {}
    for row in rows:
        per_day[row.day] = per_day.get(row.day, 0.0) + float(getattr(row.snapshot, metric))
    days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    return [SeriesPointOut(date=day, value=per_day.get(day, 0.0)) for day in days]


def _sort_value(row: Row, sort: str) -> float | None:
    snap = row.snapshot
    if sort == "published_at":
        return row.published_at.timestamp()
    if sort == "views":
        return float(snap.views)
    if sort == "avg_view_pct":
        return snap.avg_view_pct
    return snap.ctr  # ctr: pode ser None (sem impressões)


@router.get("/publications", response_model=PublicationsPageOut)
async def publications(
    session: SessionDep,
    context: ProjectContextDep,
    from_: Annotated[date | None, Query(alias="from")] = None,
    to: date | None = None,
    sort: Literal["published_at", "views", "avg_view_pct", "ctr"] = "published_at",
    order: Literal["asc", "desc"] = "desc",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PublicationsPageOut:
    start, end = _period(from_, to)
    rows = _in(await _rows(session, context.project_id), start, end)
    # Valores ausentes (ex.: CTR sem impressões) ficam sempre no fim, em qualquer ordem.
    present = [row for row in rows if _sort_value(row, sort) is not None]
    absent = [row for row in rows if _sort_value(row, sort) is None]
    present.sort(key=lambda row: _sort_value(row, sort) or 0.0, reverse=order == "desc")
    page = (present + absent)[offset : offset + limit]
    items = [
        PublicationOut(
            publication_id=row.publication_id,
            production_id=row.production_id,
            title=row.title,
            published_at=row.published_at,
            window=row.snapshot.window,
            views=row.snapshot.views,
            watch_time_min=row.snapshot.watch_time_min,
            avg_view_pct=row.snapshot.avg_view_pct,
            subs_gained=row.snapshot.subs_gained,
            impressions=row.snapshot.impressions,
            ctr=row.snapshot.ctr,
        )
        for row in page
    ]
    return PublicationsPageOut(items=items, total=len(rows), limit=limit, offset=offset)


@production_router.get("/retention", response_model=RetentionOut)
async def retention(
    session: SessionDep,
    context: ProjectContextDep,
    production_id: uuid.UUID,
) -> RetentionOut:
    """Curva de retenção do vídeo mais maduro da produção, com marcadores e queda por cena."""
    await get_production_or_404(session, context.project_id, production_id)
    candidates = (
        await session.scalars(
            select(AnalyticsSnapshot)
            .join(Publication, Publication.id == AnalyticsSnapshot.publication_id)
            .where(
                Publication.production_id == production_id,
                AnalyticsSnapshot.window.in_(FIXED_WINDOWS),
            )
        )
    ).all()
    with_curve = [snap for snap in candidates if snap.retention_curve]
    if not with_curve:
        return RetentionOut(duration_s=0.0, curve=[], markers=[], drops=[])
    best = max(with_curve, key=lambda snap: (WINDOW_RANK[snap.window], snap.views))
    curve = [
        (float(pair[0]), float(pair[1])) for pair in best.retention_curve or [] if len(pair) >= 2
    ]

    master = (
        await session.scalars(
            select(AudioMaster)
            .where(AudioMaster.production_id == production_id)
            .order_by(AudioMaster.created_at.desc())
        )
    ).first()
    curve_out = [[ratio, value] for ratio, value in curve]
    if master is None:
        return RetentionOut(duration_s=0.0, curve=curve_out, markers=[], drops=[])

    markers = scene_markers(master.scene_boundaries, master.duration_s)
    scene_uuids = [uuid.UUID(marker.scene_id) for marker in markers]
    narrations: dict[str, str] = {}
    if scene_uuids:
        scenes = (await session.scalars(select(Scene).where(Scene.id.in_(scene_uuids)))).all()
        narrations = {str(scene.id): scene.narration_text for scene in scenes}
    index_of = {marker.scene_id: position + 1 for position, marker in enumerate(markers)}
    return RetentionOut(
        duration_s=master.duration_s,
        curve=curve_out,
        markers=[
            MarkerOut(
                scene_id=marker.scene_id,
                index=index_of[marker.scene_id],
                start_s=marker.start_s,
                start_ratio=marker.start_ratio,
                narration_text=narrations.get(marker.scene_id, ""),
            )
            for marker in markers
        ],
        drops=[
            DropOut(
                scene_id=drop.scene_id,
                index=index_of[drop.scene_id],
                start_ratio=drop.start_ratio,
                retention_at_start=drop.retention_at_start,
                retention_at_end=drop.retention_at_end,
                drop=drop.drop,
            )
            for drop in drop_per_scene(curve, markers)
        ],
    )

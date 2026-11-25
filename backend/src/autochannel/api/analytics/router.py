"""Leitura do analytics por projeto (F4-T02a). Tudo filtrado pelo projeto da URL."""

import uuid
from datetime import date, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.api.deps import ProjectContext, ProjectContextDep, SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.publication import Publication
from autochannel.db.models.scene import Scene
from autochannel.domain.errors import DomainError
from autochannel.domain.timezones import local_date
from autochannel.pipeline import analytics_read as read
from autochannel.pipeline import retention as curve_math

router = APIRouter(prefix="/projects/{project_id}/analytics", tags=["analytics"])

MAX_RANGE_DAYS = 366
SUMMARY_WINDOW = read.SUMMARY_WINDOW
FromParam = Annotated[date | None, Query(alias="from")]
ToParam = Annotated[date | None, Query(alias="to")]


class SummaryOut(BaseModel):
    views: float
    watch_time_min: float
    avg_view_pct: float
    subs_gained: float
    ctr: float
    deltas: dict[str, float | None]
    estimated: bool = True  # métricas do YouTube são estimativas
    window: str = SUMMARY_WINDOW  # janela de coleta usada nas somas
    fallback_publications: int = 0  # publicações que ainda não têm a janela e entraram com outra
    from_date: date
    to_date: date


class SeriesPoint(BaseModel):
    date: date
    value: float


class PublicationRow(BaseModel):
    publication_id: uuid.UUID
    production_id: uuid.UUID
    external_id: str
    title: str
    published_on: date
    views: int
    avg_view_pct: float
    ctr: float
    window: str


class PublicationsOut(BaseModel):
    items: list[PublicationRow]


def _range(start: date | None, end: date | None, tz: str) -> tuple[date, date]:
    """Período em dias do fuso do projeto; sem datas, os últimos 28 dias até hoje (no fuso)."""
    today = local_date(utcnow(), tz)
    end_day = end or today
    start_day = start or (end_day - timedelta(days=27))
    if start_day > end_day:
        raise DomainError(code="analytics.bad_range", title="Período inválido", status=422)
    if (end_day - start_day).days + 1 > MAX_RANGE_DAYS:
        raise DomainError(code="analytics.range_too_long", title="Período longo demais", status=422)
    return start_day, end_day


def _delta(current: dict[str, float], previous: dict[str, float]) -> dict[str, float | None]:
    return {f"{key}_pct": read.pct_delta(current[key], previous[key]) for key in current}


async def _snapshots(
    session: AsyncSession, context: ProjectContext, start: date, end: date
) -> list[read.Row]:
    return await read.latest_snapshots(
        session, context.project_id, start, end, tz=context.timezone, window=SUMMARY_WINDOW
    )


@router.get("/summary", response_model=SummaryOut)
async def summary(
    context: ProjectContextDep,
    session: SessionDep,
    start: FromParam = None,
    end: ToParam = None,
) -> SummaryOut:
    start_day, end_day = _range(start, end, context.timezone)
    prev_start, prev_end = read.previous_period(start_day, end_day)
    current_rows = await _snapshots(session, context, start_day, end_day)
    current = read.summarize(current_rows)
    previous = read.summarize(await _snapshots(session, context, prev_start, prev_end))
    return SummaryOut(
        views=current["views"],
        watch_time_min=current["watch_time_min"],
        avg_view_pct=current["avg_view_pct"],
        subs_gained=current["subs_gained"],
        ctr=current["ctr"],
        deltas=_delta(current, previous),
        fallback_publications=read.fallback_count(current_rows, SUMMARY_WINDOW),
        from_date=start_day,
        to_date=end_day,
    )


@router.get("/series", response_model=list[SeriesPoint])
async def series(
    context: ProjectContextDep,
    session: SessionDep,
    metric: Literal["views", "watch_time_min", "subs_gained"] = "views",
    start: FromParam = None,
    end: ToParam = None,
) -> list[SeriesPoint]:
    start_day, end_day = _range(start, end, context.timezone)
    rows = await _snapshots(session, context, start_day, end_day)
    return [
        SeriesPoint(date=day, value=value)
        for day, value in read.series_by_day(rows, metric, context.timezone)
    ]


@router.get("/publications", response_model=PublicationsOut)
async def publications(
    context: ProjectContextDep,
    session: SessionDep,
    sort: Literal["views", "avg_view_pct", "ctr"] = "views",
    start: FromParam = None,
    end: ToParam = None,
) -> PublicationsOut:
    start_day, end_day = _range(start, end, context.timezone)
    rows = read.sort_rows(await _snapshots(session, context, start_day, end_day), sort)
    return PublicationsOut(
        items=[
            PublicationRow(
                publication_id=row.publication_id,
                production_id=row.production_id,
                external_id=row.title_hint,
                title=row.title,
                published_on=local_date(row.published_at, context.timezone),
                views=row.snapshot.views,
                avg_view_pct=row.snapshot.avg_view_pct,
                ctr=row.snapshot.ctr,
                window=row.snapshot.window,
            )
            for row in rows
        ]
    )


class RetentionMarkerOut(BaseModel):
    scene_id: str
    index: int
    start_ratio: float
    narration: str


class RetentionDropOut(BaseModel):
    scene_id: str
    index: int
    start_ratio: float
    end_ratio: float
    retention_at_start: float
    retention_at_end: float
    drop: float


class RetentionOut(BaseModel):
    curve: list[float]
    markers: list[RetentionMarkerOut]
    drops: list[RetentionDropOut]
    estimated: bool = True


@router.get("/productions/{production_id}/retention", response_model=RetentionOut)
async def retention(
    production_id: uuid.UUID, context: ProjectContextDep, session: SessionDep
) -> RetentionOut:
    """Curva de retenção do vídeo mais recente da produção, com marcas nas cenas (F4-T02b)."""
    snapshot = await session.scalar(
        select(AnalyticsSnapshot)
        .join(Publication, Publication.id == AnalyticsSnapshot.publication_id)
        .where(
            Publication.production_id == production_id,
            AnalyticsSnapshot.project_id == context.project_id,
            AnalyticsSnapshot.retention_curve.is_not(None),
        )
        .order_by(AnalyticsSnapshot.captured_at.desc())
        .limit(1)
    )
    audio = await session.scalar(
        select(AudioMaster)
        .where(
            AudioMaster.production_id == production_id, AudioMaster.project_id == context.project_id
        )
        .order_by(AudioMaster.created_at.desc())
        .limit(1)
    )
    curve = [float(v) for v in (snapshot.retention_curve or [])] if snapshot else []
    if audio is None or not audio.scene_boundaries or not curve:
        return RetentionOut(curve=curve, markers=[], drops=[])

    markers = curve_math.scene_markers(audio.scene_boundaries, audio.duration_s)
    scene_ids = [_uuid_or_none(m.scene_id) for m in markers]
    narrations = await _narrations(
        session, context.project_id, [sid for sid in scene_ids if sid is not None]
    )
    drops = curve_math.drop_per_scene(curve, markers)
    return RetentionOut(
        curve=curve,
        markers=[
            RetentionMarkerOut(
                scene_id=m.scene_id,
                index=m.index,
                start_ratio=m.start_ratio,
                narration=narrations.get(m.scene_id, ""),
            )
            for m in markers
        ],
        drops=[
            RetentionDropOut(
                scene_id=d.scene_id,
                index=d.index,
                start_ratio=d.start_ratio,
                end_ratio=d.end_ratio,
                retention_at_start=d.retention_at_start,
                retention_at_end=d.retention_at_end,
                drop=d.drop,
            )
            for d in drops
        ],
    )


def _uuid_or_none(value: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


async def _narrations(
    session: AsyncSession, project_id: uuid.UUID, ids: list[uuid.UUID]
) -> dict[str, str]:
    if not ids:
        return {}
    rows = await session.scalars(
        select(Scene).where(Scene.id.in_(ids), Scene.project_id == project_id)
    )
    return {str(scene.id): scene.narration_text for scene in rows}

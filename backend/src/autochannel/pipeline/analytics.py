"""Coleta do YouTube Analytics em D+1, D+7 e D+28 (F4-T01).

Dois jobs, sempre pela fila (ARQUITETURA §4.1 e §5.5):
- `analytics.schedule` {}: para cada publicação `uploaded` com id do vídeo, usa `due_windows` e
  enfileira `analytics.collect` das janelas devidas e ainda não coletadas. Idempotente: a chave
  `sha256("<publication_id>:<window>")` impede duplicar um job já na fila ou já concluído.
- `analytics.collect` {publication_id, window}: faz as três consultas `reports.query` (núcleo,
  impressões/CTR e retenção), grava o snapshot por upsert (chave publication_id + window) e
  publica `analytics.updated`. Cada consulta reserva 1 unidade da cota `YOUTUBE_ANALYTICS`, e
  essa reserva fica registrada em `usage_records` (`metric="quota_units"`).

Os testes trocam `_access_token` e `_http_client` por fakes (nada de API real).
"""

import hashlib
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.analytics_snapshot import FIXED_WINDOWS, AnalyticsSnapshot
from autochannel.db.models.job import Job
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.jobs.types import Capability, JobStatus
from autochannel.pipeline.analytics_schedule import WINDOWS, due_windows
from autochannel.publishers import quota
from autochannel.publishers.youtube.analytics import (
    CORE_METRICS,
    IMPRESSION_METRICS,
    RETENTION_METRICS,
    query_rows,
)
from autochannel.publishers.youtube.comments import REQUEST_TIMEOUT
from autochannel.publishers.youtube.tokens import access_token_for
from autochannel.publishers.youtube.upload import UploadAuth
from autochannel.secrets.kek import KekProvider

PLATFORM = "youtube"
SCHEDULE_JOB = "analytics.schedule"
COLLECT_JOB = "analytics.collect"
ACCOUNT_CONNECTED = "connected"
PUBLICATION_UPLOADED = "uploaded"
ANALYTICS_RATE_KEY = "youtube_analytics:default"  # TODO(F1-T24b): chave por cliente OAuth
UPDATED_EVENT = "analytics.updated"
RETRY_STATUSES = {JobStatus.FAILED.value, JobStatus.DEAD.value, JobStatus.CANCELLED.value}


def collect_key(publication_id: uuid.UUID, window: str) -> str:
    """Chave de idempotência de uma coleta: mesma publicação e janela, mesma chave."""
    return hashlib.sha256(f"{publication_id}:{window}".encode()).hexdigest()


def _aware(moment: datetime) -> datetime:
    """O SQLite devolve datetimes sem fuso: tratamos como UTC (o banco grava UTC)."""
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def published_at_of(publication: Publication) -> datetime | None:
    """Data de publicação. O modelo não guarda `published_at`: usa `scheduled_at` (publicação
    agendada no YouTube) ou, na falta dele, `updated_at`, gravado quando a linha virou `uploaded`.
    """
    moment = publication.scheduled_at or publication.updated_at
    return _aware(moment) if moment is not None else None


def _http_client() -> httpx.AsyncClient:
    """Cliente HTTP do job. Testes trocam esta função por um `MockTransport`."""
    return httpx.AsyncClient(timeout=REQUEST_TIMEOUT)


async def _access_token(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
    """Token de acesso da conta. Testes trocam esta função para não tocar no cofre."""
    if ctx.kek is None:
        raise PermanentError("analytics.no_kek", "cofre de credenciais não configurado")
    kek: KekProvider = ctx.kek
    try:
        return await access_token_for(session, kek, account)
    except PermanentError as error:
        if error.code == "youtube.token_revoked":
            # Grava a conta revogada antes de o erro desfazer a sessão (a UI pede reconexão).
            await session.commit()
        raise


def _auth(ctx: JobContext, account_id: uuid.UUID, token: str) -> UploadAuth:
    """Token com renovação: um 401 pede outro access token ao cofre, pela conta."""

    async def renew() -> str:
        async with ctx.session_factory() as session:
            account = await session.get(SocialAccount, account_id)
            if account is None:
                raise PermanentError("analytics.account_unavailable", "conta do YouTube sumiu")
            fresh = await _access_token(session, ctx, account)
            await session.commit()
            return fresh

    return UploadAuth(token=token, renew=renew)


async def _reserve_quota(ctx: JobContext, project_id: uuid.UUID) -> None:
    """Reserva 1 unidade (`reports.query`) antes de cada consulta. Sem cota, adia o job."""
    async with ctx.session_factory() as session:
        decision = await quota.reserve(
            session,
            quota.YOUTUBE_ANALYTICS,
            "reports.query",
            now=utcnow(),
            project_id=project_id,
            job_id=ctx.job_id,
        )
        await session.commit()
    if decision.allowed:
        return
    if decision.next_available_at is None:  # check() sempre devolve o horário quando nega
        raise PermanentError("quota.invalid_decision", "cota negada sem horário")
    raise DeferredError("quota.exhausted", decision.next_available_at, "cota do Analytics esgotada")


def _int(value: Any) -> int:
    return int(value or 0)


def _float(value: Any) -> float:
    return float(value or 0.0)


def _curve(rows: list[dict[str, Any]]) -> list[list[float]]:
    """Pares (razão do tempo, retenção) das linhas que trazem as duas colunas."""
    return [
        [float(row["elapsedVideoTimeRatio"]), float(row["audienceWatchRatio"])]
        for row in rows
        if "elapsedVideoTimeRatio" in row and "audienceWatchRatio" in row
    ]


def _fill(
    snapshot: AnalyticsSnapshot,
    core: dict[str, Any],
    impressions: dict[str, Any],
    curve: list[list[float]],
) -> None:
    snapshot.views = _int(core.get("views"))
    snapshot.watch_time_min = _int(core.get("estimatedMinutesWatched"))
    snapshot.avg_view_duration_s = _float(core.get("averageViewDuration"))
    snapshot.avg_view_pct = _float(core.get("averageViewDurationPercentage"))
    snapshot.likes = _int(core.get("likes"))
    snapshot.comments = _int(core.get("comments"))
    snapshot.shares = _int(core.get("shares"))
    snapshot.subs_gained = _int(core.get("subscribersGained"))
    # Sem a consulta de impressões (sem linha), o snapshot fica sem CTR em vez de zero enganoso.
    has_impressions = "impressions" in impressions
    snapshot.impressions = _int(impressions["impressions"]) if has_impressions else None
    snapshot.ctr = (
        _float(impressions.get("impressionsClickThroughRate")) if has_impressions else None
    )
    snapshot.retention_curve = curve or None


# --------------------------------------------------------------------------------------------
# analytics.schedule
# --------------------------------------------------------------------------------------------


@job_handler(SCHEDULE_JOB)
async def schedule_collections(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Enfileira as janelas devidas das publicações `uploaded`. Devolve quantos jobs novos."""
    now = utcnow()
    enqueued = 0
    async with ctx.session_factory() as session:
        publications = (
            await session.execute(
                select(
                    Publication.id,
                    Publication.project_id,
                    Publication.scheduled_at,
                    Publication.updated_at,
                ).where(
                    Publication.platform == PLATFORM,
                    Publication.status == PUBLICATION_UPLOADED,
                    Publication.external_id.is_not(None),
                )
            )
        ).all()
        for publication_id, project_id, scheduled_at, updated_at in publications:
            published = _aware(scheduled_at or updated_at) if (scheduled_at or updated_at) else None
            collected = set(
                (
                    await session.scalars(
                        select(AnalyticsSnapshot.window).where(
                            AnalyticsSnapshot.publication_id == publication_id
                        )
                    )
                ).all()
            )
            for window in due_windows(published, collected, now):
                key = collect_key(publication_id, window)
                existing = await session.scalar(select(Job).where(Job.idempotency_key == key))
                if existing is not None and existing.status not in RETRY_STATUSES:
                    continue  # já na fila, em execução ou concluída
                await enqueue(
                    session,
                    COLLECT_JOB,
                    {"publication_id": str(publication_id), "window": window},
                    now=now,
                    project_id=project_id,
                    rate_key=ANALYTICS_RATE_KEY,
                    required_capability=Capability.IO,
                    idempotency_key=key,
                )
                enqueued += 1
        await session.commit()
    return {"enqueued": enqueued}


# --------------------------------------------------------------------------------------------
# analytics.collect
# --------------------------------------------------------------------------------------------


@job_handler(COLLECT_JOB)
async def collect_analytics(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    publication_id = uuid.UUID(str(payload["publication_id"]))
    window = str(payload["window"])
    if window not in FIXED_WINDOWS:
        raise PermanentError("analytics.window_invalid", "janela desconhecida")

    async with ctx.session_factory() as session:
        publication = await session.get(Publication, publication_id)
        if (
            publication is None
            or publication.status != PUBLICATION_UPLOADED
            or publication.external_id is None
        ):
            raise PermanentError("analytics.publication_unavailable", "publicação não publicada")
        account = await session.get(SocialAccount, publication.social_account_id)
        if account is None or account.status != ACCOUNT_CONNECTED:
            raise PermanentError("analytics.account_unavailable", "conta do YouTube indisponível")
        published = published_at_of(publication)
        if published is None:
            raise PermanentError("analytics.no_publish_date", "publicação sem data")
        project_id = publication.project_id
        video_id = str(publication.external_id)
        account_id = account.id
        token = await _access_token(session, ctx, account)
        await session.commit()

    published_day = published.astimezone(UTC).date()
    start: date = published_day
    end: date = published_day + timedelta(days=WINDOWS[window])
    auth = _auth(ctx, account_id, token)
    video_filter = f"video=={video_id}"

    async with _http_client() as client:

        async def run(metrics: tuple[str, ...], dimensions: str) -> list[dict[str, Any]]:
            await _reserve_quota(ctx, project_id)
            return await query_rows(
                client,
                auth,
                metrics=metrics,
                start=start,
                end=end,
                dimensions=dimensions,
                filters=video_filter,
            )

        core_rows = await run(CORE_METRICS, "video")
        impression_rows = await run(IMPRESSION_METRICS, "video")
        retention_rows = await run(RETENTION_METRICS, "elapsedVideoTimeRatio")

    core = core_rows[0] if core_rows else {}
    impressions = impression_rows[0] if impression_rows else {}
    curve = _curve(retention_rows)

    async with ctx.session_factory() as session:
        snapshot = await session.scalar(
            select(AnalyticsSnapshot).where(
                AnalyticsSnapshot.publication_id == publication_id,
                AnalyticsSnapshot.window == window,
            )
        )
        if snapshot is None:
            snapshot = AnalyticsSnapshot(
                id=uuid.uuid4(),
                project_id=project_id,
                publication_id=publication_id,
                window=window,
            )
            session.add(snapshot)
        _fill(snapshot, core, impressions, curve)
        snapshot.captured_at = utcnow()
        await session.commit()
        views = snapshot.views

    if ctx.event_bus is not None:
        ctx.event_bus.publish(
            UPDATED_EVENT,
            {"publication_id": str(publication_id), "window": window},
            project_id=project_id,
        )
    return {"window": window, "views": views}

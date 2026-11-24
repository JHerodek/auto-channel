"""Jobs `analytics.schedule` e `analytics.collect` (F4-T01).

`schedule` (diário) acha as publicações no ar, pergunta a `due_windows` o que já venceu e
enfileira `analytics.collect` com chave `sha256(publicação:janela)`: rodar de novo não duplica.
`collect` faz as consultas do YouTube Analytics (métricas, impressões e curva de retenção) pelo
`rate_key` e pela cota próprios, e grava o snapshot por upsert na chave (publicação, janela).
"""

import hashlib
import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.base import utcnow
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.job import Job
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.pipeline.analytics_schedule import WINDOWS, as_utc, due_windows
from autochannel.pipeline.insights import JOB_TYPE as INSIGHTS_JOB
from autochannel.pipeline.insights import REPORT_PERIOD as INSIGHTS_WINDOW
from autochannel.providers.registry import llm_rate_key
from autochannel.publishers import quota
from autochannel.publishers.youtube import analytics as yt
from autochannel.publishers.youtube.tokens import access_token_for

COLLECT = "analytics.collect"
RATE_KEY = "youtube_analytics:default"  # TODO(F4-T01): chave por cliente OAuth, como em F1-T24b
LIVE_STATUSES = ("uploaded", "scheduled_remote")
QUERIES_PER_WINDOW = 3  # métricas, impressões e curva de retenção


def snapshot_key(publication_id: uuid.UUID, window: str) -> str:
    return hashlib.sha256(f"{publication_id}:{window}".encode()).hexdigest()


def insights_key(publication_id: uuid.UUID, window: str) -> str:
    """Chave do job de insights: prefixada, para não colidir com a chave do `analytics.collect`."""
    return hashlib.sha256(f"insights:{publication_id}:{window}".encode()).hexdigest()


def _window_dates(published_at: datetime, days: int) -> tuple[str, str]:
    """Intervalo da janela em datas ISO: do dia da publicação até `days` dias depois."""
    start = as_utc(published_at).date()
    return start.isoformat(), (start + timedelta(days=days)).isoformat()


def _snapshot_upsert(
    publication_id: uuid.UUID,
    project_id: uuid.UUID,
    window: str,
    fields: dict[str, Any],
    now: datetime,
) -> Any:
    """INSERT ... ON CONFLICT na chave única (publication_id, window): um comando só no banco.
    Duas coletas concorrentes da mesma janela não geram duas linhas nem erro de unicidade."""
    values = {
        "id": uuid.uuid4(),
        "project_id": project_id,
        "publication_id": publication_id,
        "window": window,
        "captured_at": now,
        "created_at": now,
        "updated_at": now,
        **fields,
    }
    statement = sqlite_insert(AnalyticsSnapshot).values(values)
    return statement.on_conflict_do_update(
        index_elements=["publication_id", "window"],
        set_={**fields, "captured_at": now, "updated_at": now},
    )


async def _token_for(session: AsyncSession, ctx: JobContext, account: SocialAccount) -> str:
    """Token da conta. Testes trocam esta função para não tocar no cofre."""
    if ctx.kek is None:
        raise PermanentError("analytics.no_kek", "cofre de credenciais não configurado")
    return await access_token_for(session, ctx.kek, account)


async def _fetch(
    external_id: str, published_at: datetime, window: str, token: str
) -> dict[str, Any]:
    """Faz as três consultas da janela e devolve os campos do snapshot."""
    start, end = _window_dates(published_at, WINDOWS[window])
    auth = yt.AnalyticsAuth(token=token, renew=None)
    main = await yt.query_report(
        auth, yt.video_params(external_id, start, end, yt.CHANNEL_METRICS, "video")
    )
    impressions = await yt.query_report(
        auth, yt.video_params(external_id, start, end, yt.IMPRESSION_METRICS, "video")
    )
    curve = await yt.query_report(
        auth,
        yt.video_params(external_id, start, end, yt.RETENTION_METRICS, "elapsedVideoTimeRatio"),
    )
    values = yt.parse_rows(main)
    imp = yt.parse_rows(impressions)
    series = yt.parse_series(curve, "elapsedVideoTimeRatio", "audienceWatchRatio")
    return {
        "views": int(values.get("views", 0)),
        "watch_time_min": values.get("estimatedMinutesWatched", 0.0),
        "avg_view_duration_s": values.get("averageViewDuration", 0.0),
        "avg_view_pct": values.get("averageViewDurationPercentage", 0.0),
        "likes": int(values.get("likes", 0)),
        "comments": int(values.get("comments", 0)),
        "shares": int(values.get("shares", 0)),
        "subs_gained": int(values.get("subscribersGained", 0)),
        "impressions": int(imp.get("impressions", 0)),
        "ctr": imp.get("impressionsClickThroughRate", 0.0),
        "retention_curve": [value for _, value in series] or None,
    }


@job_handler("analytics.schedule")
async def schedule_analytics(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Enfileira as janelas vencidas. Sem `published_at` a publicação não entra na coleta: o
    motivo fica contado no resultado do job (sem fallback para `scheduled_at` ou `updated_at`)."""
    now = utcnow()
    enqueued = 0
    no_published_at = 0
    async with ctx.session_factory() as session:
        publications = (
            await session.scalars(
                select(Publication).where(
                    Publication.status.in_(LIVE_STATUSES),
                    Publication.external_id.is_not(None),
                )
            )
        ).all()
        for publication in publications:
            if publication.published_at is None:
                no_published_at += 1
                continue
            collected = set(
                await session.scalars(
                    select(AnalyticsSnapshot.window).where(
                        AnalyticsSnapshot.publication_id == publication.id
                    )
                )
            )
            for window in due_windows(publication.published_at, collected, now):
                key = snapshot_key(publication.id, window)
                existed = await session.scalar(select(Job.id).where(Job.idempotency_key == key))
                if existed is not None:
                    continue
                await enqueue(
                    session,
                    COLLECT,
                    {"publication_id": str(publication.id), "window": window},
                    now=now,
                    project_id=publication.project_id,
                    rate_key=RATE_KEY,
                    idempotency_key=key,
                )
                enqueued += 1
        await session.commit()
    return {"enqueued": enqueued, "skipped": {"no_published_at": no_published_at}}


@job_handler(COLLECT)
async def collect_analytics(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    publication_id = uuid.UUID(str(payload["publication_id"]))
    window = str(payload["window"])
    if window not in WINDOWS:
        raise PermanentError("analytics.window", f"janela desconhecida: {window}")

    # 1) leitura, cota e token; a cota é reservada antes de qualquer consulta
    async with ctx.session_factory() as session:
        publication = await session.get(Publication, publication_id)
        if (
            publication is None
            or publication.external_id is None
            or publication.published_at is None
        ):
            raise PermanentError("analytics.not_published", "publicação sem vídeo no ar")
        account = await session.get(SocialAccount, publication.social_account_id)
        if account is None or account.status == "disconnected":
            raise PermanentError("analytics.account_disconnected", "reconecte o canal do YouTube")
        external_id = publication.external_id
        published_at = publication.published_at
        project_id = publication.project_id
        token = await _token_for(session, ctx, account)
        for _ in range(QUERIES_PER_WINDOW):
            decision = await quota.reserve(
                session,
                quota.YOUTUBE_ANALYTICS,
                "reports.query",
                now=utcnow(),
                project_id=project_id,
                job_id=ctx.job_id,
            )
            if not decision.allowed:
                await session.rollback()
                if decision.next_available_at is None:
                    raise PermanentError("quota.invalid_decision", "cota negada sem horário")
                raise DeferredError(
                    "analytics.quota_exceeded",
                    decision.next_available_at,
                    "cota diária do Analytics esgotada",
                )
        await session.commit()

    # 2) rede, fora de qualquer sessão de banco
    fields = await _fetch(external_id, published_at, window, token)

    # 3) gravação atômica: INSERT ... ON CONFLICT (publicação, janela) DO UPDATE, sem select antes
    now = utcnow()
    async with ctx.session_factory() as session:
        await session.execute(_snapshot_upsert(publication_id, project_id, window, fields, now))
        # D+7 com curva gravada: dispara os insights da publicação, na mesma transação. A chave
        # é por publicação e janela, então coletar d7 de novo não duplica o job.
        if window == INSIGHTS_WINDOW and fields["retention_curve"]:
            await enqueue(
                session,
                INSIGHTS_JOB,
                {"publication_id": str(publication_id)},
                now=now,
                project_id=project_id,
                rate_key=await llm_rate_key(session, project_id),
                idempotency_key=insights_key(publication_id, window),
            )
        await session.commit()

    if ctx.event_bus is not None:
        ctx.event_bus.publish(
            "analytics.updated",
            {"publication_id": str(publication_id), "window": window},
            project_id=project_id,
        )
    return {"window": window, "views": fields["views"]}

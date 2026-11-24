"""Monetização: estágio frente ao YouTube Partner Program (F4-T07). Funções puras, sem I/O.

Os limites vêm de `YppThresholds` (configuráveis pelo namespace `strategy`, não fixos no código).
O estágio é uma estimativa: a API traz horas totais e o YouTube conta só exibição pública; o
Studio é a fonte oficial. A extrapolação usa o ritmo dos últimos 28 dias.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from sqlalchemy import select

from autochannel.db.base import utcnow
from autochannel.db.models.project import Project
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.jobs.errors import DeferredError, PermanentError
from autochannel.jobs.registry import JobContext, job_handler, today_in
from autochannel.publishers import quota
from autochannel.publishers.youtube import analytics as yt
from autochannel.publishers.youtube.tokens import access_token_for

# Limites da ficha F4-T07. A conferência na página oficial do YPP está PENDENTE
# (sem acesso ao domínio na execução); ver docs/conformidade/politicas-plataformas.md.
YPP_VERIFIED_ON = "2026-11-24"


@dataclass(frozen=True)
class YppThresholds:
    subscribers: int = 1000
    watch_hours_12m: int = 4000
    shorts_views_90d: int = 10_000_000
    verified_on: str = YPP_VERIFIED_ON


@dataclass(frozen=True)
class YppProgress:
    pct_subscribers: float
    pct_hours: float
    pct_shorts: float
    eligible_long: bool
    eligible_shorts: bool
    eta_days: int | None  # só pelos critérios de vídeo longo; None se o ritmo é ≤ 0


def _pct(value: float, target: int) -> float:
    return round(min(100.0, value * 100.0 / target), 1)


def _eta_days(remaining: float, growth_28d: float) -> float | None:
    """Dias até cobrir `remaining` no ritmo de `growth_28d` por 28 dias. 0 se já cobriu."""
    if remaining <= 0:
        return 0.0
    if growth_28d <= 0:
        return None
    return remaining / (growth_28d / 28.0)


def ypp_progress(
    subs: int,
    watch_hours_12m: float,
    shorts_views_90d: int,
    thresholds: YppThresholds,
    *,
    subs_growth_28d: float = 0.0,
    hours_growth_28d: float = 0.0,
) -> YppProgress:
    """Progresso frente aos limites. ETA = o critério mais lento entre os de vídeo longo."""
    eligible_long = subs >= thresholds.subscribers and watch_hours_12m >= thresholds.watch_hours_12m
    eligible_shorts = shorts_views_90d >= thresholds.shorts_views_90d

    eta: float | None
    if eligible_long:
        eta = 0.0
    else:
        etas = [
            _eta_days(thresholds.subscribers - subs, subs_growth_28d),
            _eta_days(thresholds.watch_hours_12m - watch_hours_12m, hours_growth_28d),
        ]
        eta = None if any(e is None for e in etas) else max(e for e in etas if e is not None)

    return YppProgress(
        pct_subscribers=_pct(subs, thresholds.subscribers),
        pct_hours=_pct(watch_hours_12m, thresholds.watch_hours_12m),
        pct_shorts=_pct(shorts_views_90d, thresholds.shorts_views_90d),
        eligible_long=eligible_long,
        eligible_shorts=eligible_shorts,
        eta_days=None if eta is None else round(eta),
    )


MONETIZATION_KIND = "monetization"
COLLECT = "monetization.collect"
ESTIMATE_NOTICE = (
    "As horas e os inscritos vêm da API do YouTube e são estimativas. O YouTube conta só a "
    "exibição pública; o Studio é a fonte oficial."
)


def thresholds_from(values: Mapping[str, Any]) -> YppThresholds:
    """Limites do namespace `strategy` (F4-T07); ausentes → padrões da ficha."""
    defaults = YppThresholds()
    return YppThresholds(
        subscribers=int(values.get("ypp_subscribers", defaults.subscribers)),
        watch_hours_12m=int(values.get("ypp_watch_hours_12m", defaults.watch_hours_12m)),
        shorts_views_90d=int(values.get("ypp_shorts_views_90d", defaults.shorts_views_90d)),
        verified_on=defaults.verified_on,
    )


def plan_for(progress: YppProgress) -> str:
    """Plano por regra, sem LLM, pela faixa do critério mais atrasado (inscritos ou horas)."""
    if progress.eligible_long:
        return (
            "Você já cumpre os critérios de vídeo longo: prepare a solicitação e confira no Studio."
        )
    slowest = min(progress.pct_subscribers, progress.pct_hours)
    if slowest < 25:
        return "Foque em retenção e frequência: publique com regularidade e melhore a retenção."
    if slowest < 75:
        return "Mantenha a frequência e acompanhe o ritmo de inscritos e de horas assistidas."
    return "Falta pouco: prepare a solicitação e confira os critérios no Studio."


@job_handler(COLLECT)
async def collect_monetization(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Coleta diária de inscritos e horas do canal YouTube do projeto; grava `strategy_reports`."""
    project_id = uuid.UUID(str(payload["project_id"]))

    # 1) leitura, cota e token; a cota é reservada antes de qualquer consulta
    async with ctx.session_factory() as session:
        project = await session.get(Project, project_id)
        if project is None:
            raise PermanentError("project.not_found", "projeto não existe")
        account = await session.scalar(
            select(SocialAccount)
            .where(
                SocialAccount.project_id == project_id,
                SocialAccount.platform == "youtube",
                SocialAccount.status != "disconnected",
            )
            .limit(1)
        )
        if account is None:
            raise PermanentError("monetization.no_channel", "conecte o canal do YouTube")
        if ctx.kek is None:
            raise PermanentError("monetization.no_kek", "cofre de credenciais não configurado")
        token = await access_token_for(session, ctx.kek, account)
        # Duas consultas de Analytics (365 e 28 dias) e 1 unidade de channels.list.
        planned = (
            (quota.YOUTUBE_ANALYTICS, "reports.query"),
            (quota.YOUTUBE_ANALYTICS, "reports.query"),
            (quota.YOUTUBE, "channels.list"),
        )
        for rule, operation in planned:
            decision = await quota.reserve(
                session, rule, operation, now=utcnow(), project_id=project_id, job_id=ctx.job_id
            )
            if not decision.allowed:
                await session.rollback()
                if decision.next_available_at is None:
                    raise PermanentError("quota.invalid_decision", "cota negada sem horário")
                raise DeferredError(
                    "monetization.quota_exceeded",
                    decision.next_available_at,
                    "cota diária esgotada",
                )
        await session.commit()
        timezone = project.timezone

    # 2) rede, fora de qualquer sessão de banco
    today = today_in(timezone, utcnow())
    end = today.isoformat()
    auth = yt.AnalyticsAuth(token=token, renew=None)
    long_rows = yt.parse_rows(
        await yt.query_report(
            auth, yt.channel_totals_params((today - timedelta(days=365)).isoformat(), end)
        )
    )
    recent_rows = yt.parse_rows(
        await yt.query_report(
            auth, yt.channel_totals_params((today - timedelta(days=28)).isoformat(), end)
        )
    )
    subscribers = await yt.fetch_subscriber_count(token)

    content: dict[str, Any] = {
        "collected_on": end,
        "subscribers": subscribers,
        "watch_hours_12m": round(long_rows.get("estimatedMinutesWatched", 0.0) / 60, 2),
        "hours_growth_28d": round(recent_rows.get("estimatedMinutesWatched", 0.0) / 60, 2),
        "subs_growth_28d": int(
            recent_rows.get("subscribersGained", 0.0) - recent_rows.get("subscribersLost", 0.0)
        ),
        "shorts_views_90d": None,  # não coletado nesta versão
        "estimated": True,
    }

    # 3) gravação: um relatório por dia (o do dia é regravado)
    async with ctx.session_factory() as session:
        report = await session.scalar(
            select(StrategyReport).where(
                StrategyReport.project_id == project_id,
                StrategyReport.kind == MONETIZATION_KIND,
                StrategyReport.period == end,
            )
        )
        if report is None:
            session.add(
                StrategyReport(
                    project_id=project_id,
                    kind=MONETIZATION_KIND,
                    period=end,
                    content=content,
                    model="",
                    applied=False,
                )
            )
        else:
            report.content = content
        await session.commit()
    return {"period": end, "subscribers": subscribers}

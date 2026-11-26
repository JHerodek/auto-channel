"""Cliente do YouTube Analytics `reports.query` (F4-T01).

Formato da consulta: `reports.query` com `ids=channel==MINE`, `dimensions` e `filters=video==<id>`.
A doc pública diz que o custo de cada consulta é calculado pelo servidor e não traz um número fixo
(por isso `quota.py` usa um limite conservador marcado com TODO). Os nomes das métricas vêm da
ficha F4-T01 e NÃO foram conferidos contra a doc viva: conferir antes da Etapa final.

O parser monta um dicionário pelo nome da coluna, nunca pela posição, e ignora colunas novas.
"""

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.youtube.auth import CHANNELS_ENDPOINT

# Motivos de 403 que são cota ou limite de taxa (repetíveis), não permissão.
QUOTA_REASONS = frozenset(
    {"quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded", "dailyLimitExceeded"}
)
REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
PLATFORM = "youtube_analytics"
# `rate_key` padrão das chamadas ao YouTube Analytics (usado onde não há conta à mão). A coleta
# de analytics e a de monetização chaveiam por conta com `youtube_analytics_rate_key`, no mesmo
# padrão `<plataforma>:<id>` dos outros provedores; o limite vem do prefixo, sem número novo.
# A cota diária continua contada por `quota.YOUTUBE_ANALYTICS` (uma só para o cliente).
YOUTUBE_ANALYTICS_RATE_KEY = "youtube_analytics:default"


def youtube_analytics_rate_key(account_id: uuid.UUID | None) -> str:
    """`rate_key` do Analytics por conta conectada; sem conta, a chave padrão."""
    if account_id is None:
        return YOUTUBE_ANALYTICS_RATE_KEY
    return f"youtube_analytics:{account_id}"


CHANNEL_METRICS = (
    "views,estimatedMinutesWatched,averageViewDuration,averageViewDurationPercentage,"
    "likes,comments,shares,subscribersGained"
)
IMPRESSION_METRICS = "impressions,impressionsClickThroughRate"
RETENTION_METRICS = "audienceWatchRatio,relativeRetentionPerformance"


def parse_rows(payload: dict[str, Any]) -> dict[str, float]:
    """Primeira linha da resposta como `{nome_da_coluna: valor}`. Sem linhas → `{}`."""
    headers = [str(h.get("name", "")) for h in payload.get("columnHeaders", [])]
    rows = payload.get("rows") or []
    if not rows:
        return {}
    values: dict[str, float] = {}
    for name, value in zip(headers, rows[0], strict=False):
        if name and value is not None:
            values[name] = float(value)
    return values


def parse_series(payload: dict[str, Any], key: str, value: str) -> list[tuple[float, float]]:
    """Pares `(key, value)` por nome de coluna, para a curva de retenção."""
    headers = [str(h.get("name", "")) for h in payload.get("columnHeaders", [])]
    if key not in headers or value not in headers:
        return []
    ki, vi = headers.index(key), headers.index(value)
    return [(float(row[ki]), float(row[vi])) for row in payload.get("rows") or []]


@dataclass
class AnalyticsAuth:
    token: str
    renew: Callable[[], Awaitable[str]] | None


def forbidden_reason(response: httpx.Response) -> str | None:
    """Motivo do 403 no corpo do erro do Google: `error.errors[].reason` ou `error.reason`.
    Corpo ausente, que não é JSON ou sem motivo devolve `None`."""
    try:
        body = response.json()
    except ValueError:
        return None
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, str):
        return error
    if not isinstance(error, dict):
        return None
    if isinstance(error.get("reason"), str):
        return str(error["reason"])
    for item in error.get("errors") or []:
        if isinstance(item, dict) and isinstance(item.get("reason"), str):
            return str(item["reason"])
    return None


async def query_report(
    auth: AnalyticsAuth,
    params: dict[str, str],
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> dict[str, Any]:
    """Uma consulta. 401 renova o token uma vez; 403 é permanente; 429 e 5xx são repetíveis."""
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        response = await _send(client, auth, params)
        if response.status_code == 401 and auth.renew is not None:
            auth.token = await auth.renew()
            response = await _send(client, auth, params)
    code = response.status_code
    if code == 403:
        reason = forbidden_reason(response)
        if reason in QUOTA_REASONS:
            raise RetryableError("youtube.analytics_quota", f"Analytics limitado ({reason})")
        raise PermanentError(
            "youtube.analytics_scope_missing", "reconecte o canal para liberar o Analytics"
        )
    if code == 401:
        raise PermanentError("youtube.analytics_auth", "o YouTube recusou o token")
    if code == 429 or code >= 500:
        raise RetryableError("youtube.analytics_unavailable", f"YouTube Analytics respondeu {code}")
    if code >= 400:
        raise PermanentError("youtube.analytics_rejected", f"consulta recusada ({code})")
    return dict(response.json())


async def _send(
    client: httpx.AsyncClient, auth: AnalyticsAuth, params: dict[str, str]
) -> httpx.Response:
    try:
        return await client.get(
            REPORTS_URL, params=params, headers={"Authorization": f"Bearer {auth.token}"}
        )
    except httpx.TransportError as error:
        raise RetryableError("youtube.analytics_network", str(error)) from error


def video_params(
    external_id: str, start: str, end: str, metrics: str, dimensions: str
) -> dict[str, str]:
    """Parâmetros de uma consulta por vídeo (datas ISO `AAAA-MM-DD`)."""
    return {
        "ids": "channel==MINE",
        "startDate": start,
        "endDate": end,
        "dimensions": dimensions,
        "filters": f"video=={external_id}",
        "metrics": metrics,
    }


CHANNEL_TOTALS_METRICS = "subscribersGained,subscribersLost,estimatedMinutesWatched"


def channel_totals_params(start: str, end: str) -> dict[str, str]:
    """Totais do canal, sem `dimensions` (F4-T07). As horas são de exibição total; o YouTube
    conta só exibição pública no limite do YPP, então o número é estimativa (o Studio é oficial)."""
    return {
        "ids": "channel==MINE",
        "startDate": start,
        "endDate": end,
        "metrics": CHANNEL_TOTALS_METRICS,
    }


async def fetch_subscriber_count(
    token: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> int | None:
    """Inscritos atuais via `channels.list?part=statistics&mine=true` (1 unidade de cota).

    Devolve `None` quando o canal oculta a contagem. 401/403/5xx/rede seguem as mesmas
    exceções do Analytics."""
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        try:
            response = await client.get(
                CHANNELS_ENDPOINT,
                params={"part": "statistics", "mine": "true"},
                headers={"Authorization": f"Bearer {token}"},
            )
        except httpx.TransportError as error:
            raise RetryableError("youtube.analytics_network", str(error)) from error
    code = response.status_code
    if code == 401:
        raise PermanentError("youtube.analytics_auth", "o YouTube recusou o token")
    if code == 429 or code >= 500:
        raise RetryableError("youtube.analytics_unavailable", f"channels.list respondeu {code}")
    if code >= 400:
        raise PermanentError("youtube.analytics_rejected", f"channels.list recusado ({code})")
    items = response.json().get("items") or []
    if not items:
        return None
    count = items[0].get("statistics", {}).get("subscriberCount")
    return None if count is None else int(count)

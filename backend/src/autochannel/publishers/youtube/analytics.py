"""Cliente do YouTube Analytics `reports.query` (F4-T01).

Formato da consulta: `reports.query` com `ids=channel==MINE`, `dimensions` e `filters=video==<id>`.
A doc pública diz que o custo de cada consulta é calculado pelo servidor e não traz um número fixo
(por isso `quota.py` usa um limite conservador marcado com TODO). Os nomes das métricas vêm da
ficha F4-T01 e NÃO foram conferidos contra a doc viva: conferir antes da Etapa final.

O parser monta um dicionário pelo nome da coluna, nunca pela posição, e ignora colunas novas.
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError

REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
PLATFORM = "youtube_analytics"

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

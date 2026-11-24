"""Cliente do YouTube Analytics `reports.query` (F4-T01).

Cada consulta custa 1 unidade da cota `YOUTUBE_ANALYTICS` (publishers/quota.py); o job reserva a
cota antes de chamar. As respostas são lidas pelo NOME da coluna (`columnHeaders`), nunca por
posição, e colunas inesperadas são ignoradas.

Verificação da documentação (24/11/2026): a página de limites do Analytics não informa custo de
cota por consulta nem limite diário. Por isso o limite em quota.py é provisório. As combinações de
métricas por dimensão (`CORE_METRICS`, `IMPRESSION_METRICS`, `RETENTION_METRICS`) NÃO foram
conferidas na referência de `reports.query`: conferir antes de habilitar a coleta.
"""

from collections.abc import Sequence
from datetime import date
from typing import Any

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.youtube.comments import send_authorized
from autochannel.publishers.youtube.upload import UploadAuth

REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
REQUEST_TIMEOUT = httpx.Timeout(60.0, connect=30.0)
CHANNEL_IDS = "channel==MINE"

CORE_METRICS = (
    "views",
    "estimatedMinutesWatched",
    "averageViewDuration",
    "averageViewDurationPercentage",
    "likes",
    "comments",
    "shares",
    "subscribersGained",
)
IMPRESSION_METRICS = ("impressions", "impressionsClickThroughRate")
RETENTION_METRICS = ("audienceWatchRatio", "relativeRetentionPerformance")


def parse_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Linhas da resposta como `dict` por nome de coluna. Sem `rows`, devolve lista vazia."""
    names = [str(column.get("name", "")) for column in payload.get("columnHeaders", [])]
    return [dict(zip(names, row, strict=False)) for row in payload.get("rows") or []]


def parse_summary(payload: dict[str, Any]) -> dict[str, Any]:
    """Primeira linha da resposta (consultas sem dimensão). Sem linhas, `{}`."""
    rows = parse_rows(payload)
    return rows[0] if rows else {}


def _reason(response: httpx.Response) -> str:
    try:
        return str(response.json()["error"]["errors"][0]["reason"])
    except (ValueError, KeyError, IndexError, TypeError):
        return str(response.status_code)


def raise_for_analytics(response: httpx.Response) -> None:
    """Traduz erro da Analytics API para a exceção que o job entende."""
    code = response.status_code
    if code == 403 and _reason(response) == "insufficientPermissions":
        raise PermanentError(
            "youtube.analytics_scope_missing",
            "a conta precisa ser reconectada para autorizar o YouTube Analytics",
        )
    if code == 403:
        raise PermanentError("youtube.analytics_forbidden", "YouTube Analytics recusou o acesso")
    if code == 401:
        raise PermanentError("youtube.analytics_auth", "token recusado pelo YouTube Analytics")
    if code == 429:
        raise RetryableError("youtube.analytics_rate_limited", "YouTube Analytics respondeu 429")
    if code >= 500:
        raise RetryableError("youtube.analytics_unavailable", f"YouTube Analytics respondeu {code}")
    raise PermanentError("youtube.analytics_rejected", f"YouTube Analytics recusou ({code})")


async def query_rows(
    client: httpx.AsyncClient,
    auth: UploadAuth,
    *,
    metrics: Sequence[str],
    start: date,
    end: date,
    dimensions: str | None = None,
    filters: str | None = None,
) -> list[dict[str, Any]]:
    """Uma consulta `reports.query` do canal autenticado. Erros viram exceções de job."""
    params: dict[str, str] = {
        "ids": CHANNEL_IDS,
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "metrics": ",".join(metrics),
    }
    if dimensions is not None:
        params["dimensions"] = dimensions
    if filters is not None:
        params["filters"] = filters
    response = await send_authorized(client, auth, "GET", REPORTS_URL, params=params)
    if response.status_code != 200:
        raise_for_analytics(response)
    return parse_rows(response.json())

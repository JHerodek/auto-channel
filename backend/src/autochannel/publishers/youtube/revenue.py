"""Cliente de receita do YouTube Analytics (F4-T10).

Consulta `reports.query` por dia (`dimensions=day`) para o canal (`ids=channel==MINE`), só com as
métricas marcadas "usar" no ADR-017 (`estimatedRevenue`, `estimatedAdRevenue`,
`estimatedRedPartnerRevenue`). Os valores são estimativas: a hipótese da API ainda não foi
validada pelo spike F4-T09 (conta no YPP), então este cliente é coberto só por fakes.

403 sem motivo de escopo nem de cota significa canal fora do YPP: devolve `NotMonetized`, que não
é erro. 403 por cota ou limite de taxa (`QUOTA_REASONS`) é `RetryableError`.
403 com motivo `insufficientPermissions` (escopo ausente) é erro de reconexão, como no Analytics.
A moeda é pedida como USD. Valores monetários viram `Decimal` da string do JSON, nunca `float`.
"""

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

import httpx

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.youtube.analytics import (
    QUOTA_REASONS,
    REPORTS_URL,
    AnalyticsAuth,
    forbidden_reason,
)

# Métricas "usar" provisórias (ADR-017). Outras métricas do spike entram só após decisão.
REVENUE_METRICS = "estimatedRevenue,estimatedAdRevenue,estimatedRedPartnerRevenue"

# Motivo do Google para escopo OAuth ausente (mesmo caso de `youtube.analytics_scope_missing`).
SCOPE_MISSING_REASON = "insufficientPermissions"


@dataclass(frozen=True)
class DailyRevenue:
    """Receita de um dia do canal, em `Decimal`, na moeda do canal."""

    day: date
    total: Decimal
    ads: Decimal
    premium: Decimal


@dataclass(frozen=True)
class NotMonetized:
    """Canal fora do Programa de Parcerias: estado normal, não erro."""


_QUANT = Decimal("0.0001")


def _decimal(value: Any) -> Decimal:
    """Valor da API com 4 casas (meio-par), a precisão gravada: evita regravar sem mudança."""
    if value is None:
        return Decimal("0")
    return Decimal(str(value)).quantize(_QUANT, rounding=ROUND_HALF_EVEN)


def parse_daily(payload: dict[str, Any]) -> list[DailyRevenue]:
    """Linhas da resposta por nome de coluna (nunca por posição). Ignora colunas novas."""
    headers = [str(h.get("name", "")) for h in payload.get("columnHeaders", [])]
    if "day" not in headers:
        return []
    day_index = headers.index("day")
    total_index = headers.index("estimatedRevenue") if "estimatedRevenue" in headers else None
    ads_index = headers.index("estimatedAdRevenue") if "estimatedAdRevenue" in headers else None
    premium_index = (
        headers.index("estimatedRedPartnerRevenue")
        if "estimatedRedPartnerRevenue" in headers
        else None
    )

    def pick(row: list[Any], index: int | None) -> Decimal:
        return Decimal("0") if index is None else _decimal(row[index])

    days: list[DailyRevenue] = []
    for row in payload.get("rows") or []:
        days.append(
            DailyRevenue(
                day=date.fromisoformat(str(row[day_index])),
                total=pick(row, total_index),
                ads=pick(row, ads_index),
                premium=pick(row, premium_index),
            )
        )
    return days


def daily_params(start: date, end: date) -> dict[str, str]:
    """Parâmetros de receita por dia do canal, datas inclusivas (`AAAA-MM-DD`)."""
    return {
        "ids": "channel==MINE",
        "startDate": start.isoformat(),
        "endDate": end.isoformat(),
        "dimensions": "day",
        "metrics": REVENUE_METRICS,
        # Moeda explícita: sem isso o relatório sai na moeda do canal e gravaríamos como USD.
        "currency": "USD",
    }


async def fetch_daily_revenue(
    auth: AnalyticsAuth,
    start: date,
    end: date,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[DailyRevenue] | NotMonetized:
    """Uma consulta. 401 renova o token uma vez; 403 vira `NotMonetized`, ou erro de reconexão
    quando o motivo é escopo ausente; 429/5xx repetem."""
    params = daily_params(start, end)
    async with httpx.AsyncClient(timeout=30.0, transport=transport) as client:
        response = await _send(client, auth, params)
        if response.status_code == 401 and auth.renew is not None:
            auth.token = await auth.renew()
            response = await _send(client, auth, params)
    code = response.status_code
    if code == 403:
        reason = forbidden_reason(response)
        if reason == SCOPE_MISSING_REASON:
            raise PermanentError(
                "youtube.analytics_scope_missing", "reconecte o canal para liberar o Analytics"
            )
        if reason in QUOTA_REASONS:
            # Cota ou limite de taxa não é "canal sem YPP": tenta de novo depois.
            raise RetryableError(
                "youtube.revenue_quota", f"receita limitada pelo YouTube ({reason})"
            )
        return NotMonetized()
    if code == 401:
        raise PermanentError("youtube.revenue_auth", "o YouTube recusou o token")
    if code == 429 or code >= 500:
        raise RetryableError("youtube.revenue_unavailable", f"receita respondeu {code}")
    if code >= 400:
        raise PermanentError("youtube.revenue_rejected", f"consulta de receita recusada ({code})")
    return parse_daily(dict(response.json()))


async def _send(
    client: httpx.AsyncClient, auth: AnalyticsAuth, params: dict[str, str]
) -> httpx.Response:
    try:
        return await client.get(
            REPORTS_URL, params=params, headers={"Authorization": f"Bearer {auth.token}"}
        )
    except httpx.TransportError as error:
        raise RetryableError("youtube.revenue_network", str(error)) from error

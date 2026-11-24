"""Métricas do painel de receita (F4-T13, passo 1): RPM, CPM, margem e agregações.

Funções puras, sem banco e sem `float`: dinheiro é `Decimal` em USD (a moeda do canal, T10/T12).
Os valores são **estimativas** quando vêm do YouTube; o painel sinaliza isso com `estimated_share`.

Definições (explícitas, porque a API não grava visualizações por dia nem impressões de anúncio):
- RPM = receita / visualizações x 1000 (as visualizações são as dos vídeos publicados no período);
- CPM = receita de anúncios / impressões de anúncio x 1000, só quando o coletor grava
  `metrics["ad_impressions"]`; sem isso, nulo;
- margem = receita - custo (`usage_records`) do período.

A receita efetiva de cada dia, fluxo e vídeo vem de `pick_effective` (F4-T11): nunca soma fontes
duplicadas do YouTube.
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Literal
from uuid import UUID

from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.pipeline.revenue_sources import pick_effective

CENT = Decimal("0.01")
ONE_DECIMAL = Decimal("0.1")
THOUSAND = Decimal(1000)
ZERO = Decimal(0)

GroupBy = Literal["source", "stream"]


@dataclass(frozen=True)
class Line:
    """Uma linha de receita já escolhida (efetiva), em USD."""

    source: str
    stream: str
    occurred_on: date
    publication_id: UUID | None
    amount_usd: Decimal
    is_estimated: bool
    ad_impressions: int | None = None


@dataclass(frozen=True)
class MonthRow:
    month: str  # AAAA-MM
    revenue_usd: Decimal
    cost_usd: Decimal
    margin_usd: Decimal


@dataclass(frozen=True)
class VideoRow:
    publication_id: UUID | None  # nulo = receita do canal, sem vídeo
    revenue_usd: Decimal
    views: int
    rpm: Decimal | None


def money(value: Decimal) -> Decimal:
    """Arredonda para centavos (meio-par, como o backend em `fx.py`)."""
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def per_video(revenue_usd: Decimal, videos: int) -> Decimal | None:
    """Receita média por vídeo publicado no período. Sem vídeos, `None`."""
    if videos <= 0:
        return None
    return money(revenue_usd / Decimal(videos))


def rpm(revenue_usd: Decimal, views: int) -> Decimal | None:
    """Receita por mil visualizações. Sem visualizações, não há RPM (`None`)."""
    if views <= 0:
        return None
    return money(revenue_usd * THOUSAND / Decimal(views))


def cpm(revenue_usd: Decimal, ad_impressions: int) -> Decimal | None:
    """Receita de anúncios por mil impressões de anúncio. Sem impressões, `None`."""
    if ad_impressions <= 0:
        return None
    return money(revenue_usd * THOUSAND / Decimal(ad_impressions))


def margin(revenue_usd: Decimal, cost_usd: Decimal) -> Decimal:
    """Receita - custo, em USD com centavos. Pode ser negativa."""
    return money(revenue_usd - cost_usd)


def margin_pct(revenue_usd: Decimal, margin_usd: Decimal) -> Decimal | None:
    """Margem em % da receita, com uma casa. Sem receita, `None`."""
    if revenue_usd <= 0:
        return None
    return (margin_usd / revenue_usd * 100).quantize(ONE_DECIMAL, rounding=ROUND_HALF_EVEN)


def share_pct(part: Decimal, total: Decimal) -> Decimal | None:
    """Fatia de `part` em `total`, em %, com uma casa. Sem total, `None`."""
    if total <= 0:
        return None
    return (part / total * 100).quantize(ONE_DECIMAL, rounding=ROUND_HALF_EVEN)


def effective_lines(entries: Iterable[RevenueEntry]) -> tuple[list[Line], int]:
    """Escolhe as linhas que valem (`pick_effective`) e as converte em `Line` em USD.

    Devolve também quantas linhas ficaram de fora por não ter valor em USD (moeda sem taxa).
    """
    chosen = pick_effective(list(entries))
    lines: list[Line] = []
    skipped = 0
    for entry in chosen:
        if entry.amount_usd is None:
            skipped += 1
            continue
        impressions = (entry.metrics or {}).get("ad_impressions")
        lines.append(
            Line(
                source=entry.source,
                stream=entry.stream,
                occurred_on=entry.occurred_on,
                publication_id=entry.publication_id,
                amount_usd=entry.amount_usd,
                is_estimated=entry.is_estimated,
                ad_impressions=int(impressions) if isinstance(impressions, int) else None,
            )
        )
    return lines, skipped


def total_usd(lines: Iterable[Line]) -> Decimal:
    return money(sum((line.amount_usd for line in lines), ZERO))


def estimated_usd(lines: Iterable[Line]) -> Decimal:
    return money(sum((line.amount_usd for line in lines if line.is_estimated), ZERO))


def cpm_of(lines: Iterable[Line]) -> Decimal | None:
    """CPM das linhas de anúncio que trazem impressões; sem nenhuma, `None`."""
    revenue = ZERO
    impressions = 0
    for line in lines:
        if line.stream == "ads" and line.ad_impressions is not None:
            revenue += line.amount_usd
            impressions += line.ad_impressions
    if impressions <= 0:
        return None
    return cpm(revenue, impressions)


def daily_series(lines: Iterable[Line], group: GroupBy) -> dict[date, dict[str, Decimal]]:
    """Receita por dia, separada por fonte (`source`) ou por fluxo (`stream`)."""
    series: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(lambda: ZERO))
    for line in lines:
        key = line.source if group == "source" else line.stream
        series[line.occurred_on][key] += line.amount_usd
    return {
        day: {key: money(value) for key, value in sorted(values.items())}
        for day, values in sorted(series.items())
    }


def monthly_rows(lines: Iterable[Line], costs: Mapping[date, Decimal]) -> list[MonthRow]:
    """Receita e custo por mês (AAAA-MM), com a margem de cada mês."""
    revenue: dict[str, Decimal] = defaultdict(lambda: ZERO)
    cost: dict[str, Decimal] = defaultdict(lambda: ZERO)
    for line in lines:
        revenue[line.occurred_on.strftime("%Y-%m")] += line.amount_usd
    for day, amount in costs.items():
        cost[day.strftime("%Y-%m")] += amount
    rows: list[MonthRow] = []
    for month in sorted(set(revenue) | set(cost)):
        month_revenue = money(revenue[month])
        month_cost = money(cost[month])
        rows.append(
            MonthRow(
                month=month,
                revenue_usd=month_revenue,
                cost_usd=month_cost,
                margin_usd=margin(month_revenue, month_cost),
            )
        )
    return rows


def video_rows(lines: Iterable[Line], views: Mapping[UUID, int]) -> list[VideoRow]:
    """Receita por vídeo (com o canal como uma linha nula), ordenada pela receita."""
    revenue: dict[UUID | None, Decimal] = defaultdict(lambda: ZERO)
    for line in lines:
        revenue[line.publication_id] += line.amount_usd
    rows: list[VideoRow] = []
    for publication_id, value in revenue.items():
        video_views = views.get(publication_id, 0) if publication_id is not None else 0
        rounded = money(value)
        rows.append(
            VideoRow(
                publication_id=publication_id,
                revenue_usd=rounded,
                views=video_views,
                rpm=rpm(rounded, video_views),
            )
        )
    return sorted(rows, key=lambda row: (-row.revenue_usd, str(row.publication_id or "")))

"""Registro de uso e cálculo de gasto. O gasto nunca é guardado em `budgets` (fonte única)."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.usage_record import UsageRecord

CENT = Decimal("0.0001")


def normalize_provider(value: str | None) -> str | None:
    """`" Gemini "` e `"gemini"` são o mesmo provedor; vazio vira nulo (teto do projeto inteiro)."""
    if value is None:
        return None
    cleaned = value.strip().lower()
    return cleaned or None


def month_bounds(month: date) -> tuple[date, date]:
    start = month.replace(day=1)
    end = date(start.year + 1, 1, 1) if start.month == 12 else date(start.year, start.month + 1, 1)
    return start, end


async def record_usage(
    session: AsyncSession,
    *,
    project_id: uuid.UUID,
    provider: str,
    metric: str,
    quantity: Decimal,
    cost_usd: Decimal,
    job_id: uuid.UUID | None,
    occurred_on: date,
) -> UsageRecord:
    record = UsageRecord(
        project_id=project_id,
        provider=normalize_provider(provider) or provider,
        metric=metric,
        quantity=quantity,
        cost_usd=cost_usd,
        job_id=job_id,
        occurred_on=occurred_on,
    )
    session.add(record)
    await session.flush()
    return record


async def spent_usd(
    session: AsyncSession, project_id: uuid.UUID, provider: str | None, month: date
) -> Decimal:
    """Soma o custo dos registros do mês de `month` (provedor nulo = todos)."""
    start, end = month_bounds(month)
    statement = select(func.coalesce(func.sum(UsageRecord.cost_usd), 0)).where(
        UsageRecord.project_id == project_id,
        UsageRecord.occurred_on >= start,
        UsageRecord.occurred_on < end,
    )
    provider = normalize_provider(provider)
    if provider is not None:
        statement = statement.where(UsageRecord.provider == provider)
    total = (await session.execute(statement)).scalar_one()
    return Decimal(str(total)).quantize(CENT)


async def daily_cost_usd(
    session: AsyncSession, project_id: uuid.UUID, start: date, end: date
) -> dict[date, Decimal]:
    """Custo do projeto por dia no período [start, end] (F4-T13: receita e custo).

    Só os dias com registro aparecem. A soma por período fica com quem chama.
    """
    statement = (
        select(UsageRecord.occurred_on, func.sum(UsageRecord.cost_usd))
        .where(
            UsageRecord.project_id == project_id,
            UsageRecord.occurred_on >= start,
            UsageRecord.occurred_on <= end,
        )
        .group_by(UsageRecord.occurred_on)
    )
    rows = (await session.execute(statement)).all()
    return {day: Decimal(str(total)).quantize(CENT) for day, total in rows}


async def spent_quantity(session: AsyncSession, provider: str, metric: str, month: date) -> Decimal:
    """Soma a quantidade de uma métrica do provedor no mês, em TODOS os projetos.

    Usado pelo teto de GB-s do Lambda (F6-T03b), que é da instalação inteira, não de um projeto.
    """
    start, end = month_bounds(month)
    total = (
        await session.execute(
            select(func.coalesce(func.sum(UsageRecord.quantity), 0)).where(
                UsageRecord.provider == normalize_provider(provider),
                UsageRecord.metric == metric,
                UsageRecord.occurred_on >= start,
                UsageRecord.occurred_on < end,
            )
        )
    ).scalar_one()
    return Decimal(str(total))

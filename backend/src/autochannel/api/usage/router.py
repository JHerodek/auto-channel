"""Orçamentos e resumo de gasto por projeto (F0-T20). Tudo filtrado pelo projeto da URL."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from autochannel.api.deps import ProjectContextDep, SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.budget import Budget
from autochannel.db.models.usage_record import UsageRecord
from autochannel.usage.service import month_bounds, spent_usd

router = APIRouter(prefix="/projects/{project_id}", tags=["usage"])

PERIOD = "monthly"
MonthParam = Annotated[str | None, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")]


class BudgetIn(BaseModel):
    provider: Annotated[str | None, Field(max_length=32)] = None
    limit_usd: Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
    alert_pct: Annotated[int, Field(ge=1, le=100)] = 80
    on_exceed: Literal["block_paid", "notify_only"] = "block_paid"
    is_active: bool = True


class BudgetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: str | None
    period: str
    limit_usd: float
    alert_pct: int
    on_exceed: str
    is_active: bool


class ProviderSummary(BaseModel):
    provider: str
    spent_usd: float
    limit_usd: float | None
    pct_used: float | None


class UsageSummaryOut(BaseModel):
    month: str
    by_provider: list[ProviderSummary]
    total_spent_usd: float


def _budget_out(budget: Budget) -> BudgetOut:
    return BudgetOut(
        id=budget.id,
        provider=budget.provider,
        period=budget.period,
        limit_usd=float(budget.limit_usd),
        alert_pct=budget.alert_pct,
        on_exceed=budget.on_exceed,
        is_active=budget.is_active,
    )


async def _list_budgets(session: SessionDep, project_id: uuid.UUID) -> list[Budget]:
    statement = (
        select(Budget)
        .where(Budget.project_id == project_id)
        .order_by(Budget.provider.is_(None).desc(), Budget.provider)
    )
    return list((await session.execute(statement)).scalars().all())


@router.get("/budgets", response_model=list[BudgetOut])
async def list_budgets(context: ProjectContextDep, session: SessionDep) -> list[BudgetOut]:
    return [_budget_out(b) for b in await _list_budgets(session, context.project_id)]


@router.put("/budgets", response_model=list[BudgetOut])
async def upsert_budgets(
    context: ProjectContextDep, body: list[BudgetIn], session: SessionDep
) -> list[BudgetOut]:
    """Upsert por provedor (nulo = teto do projeto inteiro) no período mensal."""
    for item in body:
        statement = select(Budget).where(
            Budget.project_id == context.project_id,
            Budget.period == PERIOD,
            Budget.provider.is_(None)
            if item.provider is None
            else Budget.provider == item.provider,
        )
        budget = (await session.execute(statement)).scalar_one_or_none()
        if budget is None:
            budget = Budget(project_id=context.project_id, provider=item.provider, period=PERIOD)
            session.add(budget)
        budget.limit_usd = item.limit_usd
        budget.alert_pct = item.alert_pct
        budget.on_exceed = item.on_exceed
        budget.is_active = item.is_active
    await session.flush()
    return [_budget_out(b) for b in await _list_budgets(session, context.project_id)]


@router.get("/usage/summary", response_model=UsageSummaryOut)
async def usage_summary(
    context: ProjectContextDep, session: SessionDep, month: MonthParam = None
) -> UsageSummaryOut:
    """Gasto do mês por provedor, com o teto mensal quando houver."""
    reference = date.fromisoformat(f"{month}-01") if month else utcnow().date().replace(day=1)
    start, end = month_bounds(reference)
    used = (
        await session.execute(
            select(UsageRecord.provider).where(
                UsageRecord.project_id == context.project_id,
                UsageRecord.occurred_on >= start,
                UsageRecord.occurred_on < end,
            )
        )
    ).scalars()
    budgets = {b.provider: b for b in await _list_budgets(session, context.project_id)}
    providers = sorted({p for p in used} | {p for p in budgets if p is not None})

    rows: list[ProviderSummary] = []
    for provider in providers:
        spent = await spent_usd(session, context.project_id, provider, reference)
        budget = budgets.get(provider)
        limit = float(budget.limit_usd) if budget is not None else None
        pct = round(float(spent) / limit * 100, 2) if limit else None
        rows.append(
            ProviderSummary(
                provider=provider,
                spent_usd=float(spent),
                limit_usd=limit,
                pct_used=pct,
            )
        )
    total = await spent_usd(session, context.project_id, None, reference)
    return UsageSummaryOut(
        month=reference.strftime("%Y-%m"),
        by_provider=rows,
        total_spent_usd=float(total),
    )

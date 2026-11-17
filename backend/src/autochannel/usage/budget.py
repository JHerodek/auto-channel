"""Freio automático de orçamento (F0-T20). Decide antes da chamada paga; não executa nada."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.budget import Budget
from autochannel.usage.service import normalize_provider, spent_usd

BLOCK_PAID = "block_paid"
NOTIFY_ONLY = "notify_only"
EXCEEDED = "budget.exceeded"


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    pct_used: float
    alert: bool
    reason: str | None


async def check_budget(
    session: AsyncSession,
    project_id: uuid.UUID,
    provider: str,
    estimated_cost_usd: Decimal,
    *,
    today: date,
) -> BudgetDecision:
    """Aplica todos os tetos ativos que valem para o provedor (o mais restritivo decide).

    A checagem não reserva o gasto: dois jobs concorrentes podem passar juntos e ultrapassar o
    teto por uma operação. O freio é um limite prático, não uma garantia contábil.
    """
    provider = normalize_provider(provider) or provider
    budgets = (
        await session.execute(
            select(Budget).where(
                Budget.project_id == project_id,
                Budget.is_active.is_(True),
                or_(Budget.provider.is_(None), Budget.provider == provider),
            )
        )
    ).scalars()

    allowed = True
    alert = False
    pct_used = 0.0
    reason: str | None = None
    for budget in budgets:
        spent = await spent_usd(session, project_id, budget.provider, today)
        projected = spent + estimated_cost_usd
        limit = Decimal(str(budget.limit_usd))
        pct = float(projected / limit * 100) if limit > 0 else 100.0
        pct_used = max(pct_used, pct)
        alert = alert or pct >= budget.alert_pct
        exceeded = projected > limit
        if exceeded and budget.on_exceed == BLOCK_PAID and estimated_cost_usd > 0:
            allowed = False
            reason = reason or EXCEEDED
    return BudgetDecision(allowed=allowed, pct_used=round(pct_used, 2), alert=alert, reason=reason)

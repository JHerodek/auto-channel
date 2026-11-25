"""Freio automático de orçamento (F0-T20). Decide antes da chamada paga; não executa nada."""

import uuid
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.budget import Budget
from autochannel.settings.service import SettingsService
from autochannel.usage.service import normalize_provider, spent_usd

# Provedores que cobram por uso: sem teto efetivo a chamada é recusada (fail-closed).
PAID_PROVIDERS = frozenset({"veo"})
NO_CAP = "budget.no_cap"
BLOCK_PAID = "block_paid"
NOTIFY_ONLY = "notify_only"
EXCEEDED = "budget.exceeded"


@dataclass(frozen=True)
class BudgetDecision:
    allowed: bool
    pct_used: float
    alert: bool
    reason: str | None


async def effective_cap_usd(
    session: AsyncSession, project_id: uuid.UUID, provider: str
) -> Decimal | None:
    """Teto mensal efetivo de um provedor pago, resolvido agora (o do projeto vence o global).

    Lê as Configurações no momento da checagem, não uma cópia antiga em `budgets`.
    """
    if provider != "veo":
        return None
    try:
        values = (await SettingsService(session).resolve_for("video_gen", project_id)).values
        return Decimal(str(values["veo"]["monthly_cap_usd"]))
    except (KeyError, TypeError, ValueError, ArithmeticError):
        return None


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
    paid = provider in PAID_PROVIDERS
    budgets = (
        await session.execute(
            select(Budget).where(
                Budget.project_id == project_id,
                Budget.is_active.is_(True),
                or_(Budget.provider.is_(None), Budget.provider == provider),
            )
        )
    ).scalars()
    # (limite, alerta %, política ao estourar) de cada teto que vale agora
    limits: list[tuple[str | None, Decimal, int, str]] = [
        (b.provider, Decimal(str(b.limit_usd)), b.alert_pct, b.on_exceed) for b in budgets
    ]
    allowed = True
    reason: str | None = None
    if paid:
        # soma-se aos tetos gravados: vale o mais restritivo
        cap = await effective_cap_usd(session, project_id, provider)
        if cap is None:
            if estimated_cost_usd > 0:
                allowed, reason = False, NO_CAP
        else:
            limits.append((provider, cap, 80, BLOCK_PAID))

    alert = False
    pct_used = 0.0
    for budget_provider, limit, alert_pct, on_exceed in limits:
        spent = await spent_usd(session, project_id, budget_provider, today)
        projected = spent + estimated_cost_usd
        pct = float(projected / limit * 100) if limit > 0 else 100.0
        pct_used = max(pct_used, pct)
        alert = alert or pct >= alert_pct
        if projected > limit and on_exceed == BLOCK_PAID and estimated_cost_usd > 0:
            allowed = False
            reason = reason or EXCEEDED
    return BudgetDecision(allowed=allowed, pct_used=round(pct_used, 2), alert=alert, reason=reason)

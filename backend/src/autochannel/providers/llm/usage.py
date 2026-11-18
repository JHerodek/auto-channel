"""Registro de uso e custo das chamadas de LLM (tokens de entrada e de saída)."""

import uuid
from datetime import date
from decimal import Decimal

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.providers.llm.port import LLMResult
from autochannel.usage.service import record_usage


async def record_llm_usage[T: BaseModel](
    session: AsyncSession,
    project_id: uuid.UUID,
    provider: str,
    result: LLMResult[T],
    job_id: uuid.UUID | None,
    today: date,
) -> None:
    """Grava duas linhas de uso (`tokens_in`, `tokens_out`). O free tier tem custo zero."""
    for metric, quantity in (("tokens_in", result.tokens_in), ("tokens_out", result.tokens_out)):
        await record_usage(
            session,
            project_id=project_id,
            provider=provider,
            metric=metric,
            quantity=Decimal(quantity),
            cost_usd=Decimal("0"),
            job_id=job_id,
            occurred_on=today,
        )

"""Chamada a provedor de LLM dentro de um job: traduz os erros para o worker (F1-T01).

429 marca o limitador (espera do `retryDelay`, ou 60 s) e vira `RetryableError`; indisponível vira
`RetryableError`; chave recusada e saída inválida viram `PermanentError`.
"""

from collections.abc import Awaitable

from pydantic import BaseModel

from autochannel.db.base import utcnow
from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.jobs.ratelimit import RateLimiter
from autochannel.jobs.registry import JobContext
from autochannel.providers.llm.errors import (
    InvalidModelOutputError,
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.llm.port import LLMResult

RATE_LIMIT_FALLBACK_S = 60.0


async def mark_rate_limited(ctx: JobContext, rate_key: str, retry_after: float | None) -> None:
    async with ctx.session_factory() as session:
        await RateLimiter().on_rate_limited(
            session, rate_key, retry_after or RATE_LIMIT_FALLBACK_S, now=utcnow()
        )
        await session.commit()


async def call_llm[T: BaseModel](
    ctx: JobContext, rate_key: str, call: Awaitable[LLMResult[T]]
) -> LLMResult[T]:
    return await guard_llm(ctx, rate_key, call)


async def guard_llm[R](ctx: JobContext, rate_key: str, call: Awaitable[R]) -> R:
    """Aguarda qualquer chamada de provedor de texto e traduz os erros para o worker (F4-T04)."""
    try:
        return await call
    except RateLimitedError as error:
        await mark_rate_limited(ctx, rate_key, error.retry_after_s)
        raise RetryableError("provider.rate_limited", str(error)) from error
    except ProviderUnavailableError as error:
        raise RetryableError("provider.unavailable", str(error)) from error
    except ProviderAuthError as error:
        raise PermanentError("provider.auth", "chave recusada pelo provedor") from error
    except InvalidModelOutputError as error:
        raise PermanentError("provider.invalid_output", str(error)) from error

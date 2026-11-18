"""Troca automática para as reservas quando o provedor principal falha de forma transitória.

Ordem: principal, depois cada reserva na ordem recebida. Uma reserva que também falha
(indisponível, 429 ou chave recusada) passa a vez para a próxima; se todas falham, o último erro
sobe e o worker decide (reagendar ou falhar).
"""

from collections.abc import Sequence

from pydantic import BaseModel

from autochannel.providers.llm.errors import (
    ProviderAuthError,
    ProviderUnavailableError,
    RateLimitedError,
)
from autochannel.providers.llm.port import LLMProvider, LLMResult

# Um 429 com espera maior que isto não vale esperar: o worker reagenda; trocamos de provedor.
LONG_WAIT_S = 60.0


class FallbackLLMProvider:
    name = "fallback"

    def __init__(
        self,
        primary: LLMProvider,
        secondary: LLMProvider | Sequence[LLMProvider],
        *,
        long_wait_s: float = LONG_WAIT_S,
        switch_on_rate_limit: bool = False,
    ) -> None:
        """`switch_on_rate_limit`: qualquer 429/quota do principal passa para as reservas, mesmo
        com espera curta (usado com o Free Tier do Gemini, onde o 429 é a cota estourada)."""
        self._primary = primary
        self._reserves: list[LLMProvider] = (
            list(secondary) if isinstance(secondary, Sequence) else [secondary]
        )
        self._long_wait_s = long_wait_s
        self._switch_on_rate_limit = switch_on_rate_limit
        self.last_used: str | None = None

    async def generate_structured[T: BaseModel](
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[T]:
        try:
            result = await self._primary.generate_structured(
                system=system, user=user, schema=schema, temperature=temperature
            )
        except ProviderUnavailableError:
            return await self._use_reserves(system, user, schema, temperature)
        except RateLimitedError as error:
            # Por padrão, espera curta ou desconhecida propaga: o worker espera e tenta de novo.
            wait = error.retry_after_s
            if not self._switch_on_rate_limit and (wait is None or wait <= self._long_wait_s):
                raise
            return await self._use_reserves(system, user, schema, temperature)
        self.last_used = self._primary.name
        return result

    async def _use_reserves[T: BaseModel](
        self, system: str, user: str, schema: type[T], temperature: float
    ) -> LLMResult[T]:
        last_error: Exception | None = None
        for reserve in self._reserves:
            try:
                result = await reserve.generate_structured(
                    system=system, user=user, schema=schema, temperature=temperature
                )
            except (ProviderUnavailableError, RateLimitedError, ProviderAuthError) as error:
                last_error = error
                continue
            self.last_used = reserve.name
            return result
        if last_error is None:  # sem reservas configuradas
            raise ProviderUnavailableError("nenhuma reserva disponível")
        raise last_error

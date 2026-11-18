"""Troca automática para o provedor secundário quando o principal falha de forma transitória."""

from pydantic import BaseModel

from autochannel.providers.llm.errors import ProviderUnavailableError, RateLimitedError
from autochannel.providers.llm.port import LLMProvider, LLMResult

# Um 429 com espera maior que isto não vale esperar: o worker reagenda; trocamos de provedor.
LONG_WAIT_S = 60.0


class FallbackLLMProvider:
    name = "fallback"

    def __init__(
        self, primary: LLMProvider, secondary: LLMProvider, *, long_wait_s: float = LONG_WAIT_S
    ) -> None:
        self._primary = primary
        self._secondary = secondary
        self._long_wait_s = long_wait_s
        self.last_used: str | None = None

    async def generate_structured[T: BaseModel](
        self, *, system: str, user: str, schema: type[T], temperature: float = 0.7
    ) -> LLMResult[T]:
        try:
            result = await self._primary.generate_structured(
                system=system, user=user, schema=schema, temperature=temperature
            )
        except ProviderUnavailableError:
            return await self._use_secondary(system, user, schema, temperature)
        except RateLimitedError as error:
            # Espera curta ou desconhecida: propaga, o worker espera e tenta de novo.
            if error.retry_after_s is None or error.retry_after_s <= self._long_wait_s:
                raise
            return await self._use_secondary(system, user, schema, temperature)
        self.last_used = self._primary.name
        return result

    async def _use_secondary[T: BaseModel](
        self, system: str, user: str, schema: type[T], temperature: float
    ) -> LLMResult[T]:
        result = await self._secondary.generate_structured(
            system=system, user=user, schema=schema, temperature=temperature
        )
        self.last_used = self._secondary.name
        return result

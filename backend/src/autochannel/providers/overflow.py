"""Transbordo para a reserva quando o limite LOCAL (rpm/rpd) do LLM principal estoura.

Sem isto, o job de LLM só esperava na fila o balde do Gemini encher. Com reserva habilitada,
o worker escolhe a primeira reserva que o PRÓPRIO limitador dela deixa passar (OVH anônimo:
2 req/min por IP e modelo) e avisa o handler por `forced_reserve`. A reserva continua sujeita
ao rate limiter (CLAUDE.md): se nenhuma passar, não há transbordo e o job espera como antes.
"""

import uuid
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.jobs.ratelimit import RateLimiter, get_limits
from autochannel.providers.registry import LLM_FACTORIES, ProviderRegistry, provider_rate_key
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService
from autochannel.settings.service import SettingsService


class ReserveOverflow:
    def __init__(self, kek: KekProvider, *, allow_fake: bool = False) -> None:
        self._kek = kek
        self._allow_fake = allow_fake

    async def __call__(
        self,
        session: AsyncSession,
        *,
        project_id: uuid.UUID | None,
        rate_key: str,
        limiter: RateLimiter,
        now: datetime,
    ) -> str | None:
        """Nome da reserva autorizada (ficha já consumida no limitador dela), ou None."""
        if project_id is None:
            return None
        settings = SettingsService(session)
        values = (await settings.resolve_for("ai", project_id)).values
        # Só vale para o job cujo rate_key é o do LLM principal de nuvem do projeto.
        if values["provider"] not in LLM_FACTORIES or provider_rate_key(values) != rate_key:
            return None
        registry = ProviderRegistry(
            CredentialService(session, self._kek), settings, allow_fake=self._allow_fake
        )
        for spec in await registry.reserve_specs(project_id, values):
            decision = await limiter.acquire(
                session, spec.rate_key, get_limits(spec.rate_key), now=now
            )
            if decision.allowed:
                return spec.name
        return None

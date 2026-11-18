"""Escolhe o adaptador de cada porta a partir das Configurações do projeto, sem if por provedor."""

import uuid
from collections.abc import Callable

from autochannel.domain.errors import DomainError
from autochannel.jobs.ratelimit import LIMITS, Limits
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.gemini import GeminiProvider
from autochannel.providers.llm.port import LLMProvider
from autochannel.secrets.service import CredentialService, ScopeRef
from autochannel.settings.service import SettingsService

# TODO(F1-T02): registrar "openai_compat" aqui quando o fallback existir.
LLM_FACTORIES: dict[str, Callable[[str, str], LLMProvider]] = {
    "gemini": lambda api_key, model: GeminiProvider(api_key, model),
}


class ProviderRegistry:
    def __init__(
        self, credentials: CredentialService, settings: SettingsService, *, allow_fake: bool
    ) -> None:
        self._credentials = credentials
        self._settings = settings
        self._allow_fake = allow_fake  # True só no perfil dev e nos testes

    async def llm(self, project_id: uuid.UUID) -> LLMProvider:
        resolved = await self._settings.resolve_for("ai", project_id)
        name = str(resolved.values["provider"])
        model = str(resolved.values["model"])
        # O limitador usa o prefixo do rate_key (nome do provedor); limites vêm das Configurações.
        LIMITS[name] = Limits(rpm=resolved.values.get("rpm"), rpd=resolved.values.get("rpd"))
        if name == "fake":
            if not self._allow_fake:
                raise _not_configured("O provedor 'fake' só existe no perfil de desenvolvimento.")
            return FakeLLMProvider(model=model)
        factory = LLM_FACTORIES.get(name)
        if factory is None:
            raise _not_configured(f"O provedor '{name}' ainda não está disponível.")
        api_key = await self._api_key(name, project_id)
        return factory(api_key, model)

    async def _api_key(self, provider: str, project_id: uuid.UUID) -> str:
        for scope in (ScopeRef("project", project_id), ScopeRef("global", None)):
            for credential in await self._credentials.list_for(scope):
                if credential.provider == provider:
                    return await self._credentials.reveal(credential.id)
        raise _not_configured(f"Nenhuma chave de API cadastrada para '{provider}'.")


def _not_configured(detail: str) -> DomainError:
    return DomainError(
        code="provider.not_configured",
        title="Provedor de IA não configurado",
        status=409,
        detail=detail,
    )

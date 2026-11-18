"""Escolhe o adaptador de cada porta a partir das Configurações do projeto, sem if por provedor."""

import uuid
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.project import Project
from autochannel.domain.errors import DomainError
from autochannel.jobs.ratelimit import LIMITS, Limits
from autochannel.providers.align.fake import FakeAlignmentProvider
from autochannel.providers.align.port import AlignmentProvider
from autochannel.providers.align.whisper import WhisperAligner
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.fallback import FallbackLLMProvider
from autochannel.providers.llm.gemini import GeminiProvider
from autochannel.providers.llm.openai_compat import OpenAICompatProvider
from autochannel.providers.llm.port import LLMProvider
from autochannel.providers.stock.fake import FakeStockProvider
from autochannel.providers.stock.pexels import PexelsProvider
from autochannel.providers.stock.port import StockMediaProvider
from autochannel.providers.tts.edge import EdgeTTSProvider
from autochannel.providers.tts.fake import FakeTTSProvider
from autochannel.providers.tts.piper import PiperProvider
from autochannel.providers.tts.port import TTSProvider
from autochannel.secrets.service import CredentialService, ScopeRef
from autochannel.settings.service import SettingsService

# Provedores "de nuvem" que precisam de chave. "openai_compat" usa base_url e é montado à parte.
LLM_FACTORIES: dict[str, Callable[[str, str], LLMProvider]] = {
    "gemini": lambda api_key, model: GeminiProvider(api_key, model),
}


# Vozes: sem chave. O Piper precisa da pasta dos modelos (baixados sob demanda, F2-T15).
DEFAULT_PIPER_MODELS_DIR = Path("data/tools/piper")
# Alinhamento: o faster-whisper baixa o modelo para cá na primeira vez (F1-T09).
DEFAULT_WHISPER_MODELS_DIR = Path("data/tools/whisper")
# Pexels: limite padrão da ficha (F1-T13). Vale desde o início do processo, não só após o 1º job.
LIMITS.setdefault("pexels", Limits(rpm=200))


class ProviderRegistry:
    def __init__(
        self,
        credentials: CredentialService,
        settings: SettingsService,
        *,
        allow_fake: bool,
        piper_models_dir: Path = DEFAULT_PIPER_MODELS_DIR,
        whisper_models_dir: Path = DEFAULT_WHISPER_MODELS_DIR,
    ) -> None:
        self._credentials = credentials
        self._settings = settings
        self._allow_fake = allow_fake  # True só no perfil dev e nos testes
        self._whisper_models_dir = whisper_models_dir
        self._tts_factories: dict[str, Callable[[], TTSProvider]] = {
            "edge": EdgeTTSProvider,
            "piper": lambda: PiperProvider(piper_models_dir),
            "fake": FakeTTSProvider,
        }

    async def llm(self, project_id: uuid.UUID) -> LLMProvider:
        resolved = await self._settings.resolve_for("ai", project_id)
        values = resolved.values
        name = str(values["provider"])
        model = str(values["model"])
        apply_limits(values)
        if name == "fake":
            if not self._allow_fake:
                raise _not_configured("O provedor 'fake' só existe no perfil de desenvolvimento.")
            return FakeLLMProvider(model=model)
        if name == "openai_compat":
            return await self._openai_compat(
                project_id, str(values["fallback_base_url"]), str(values["fallback_model"])
            )
        factory = LLM_FACTORIES.get(name)
        if factory is None:
            raise _not_configured(f"O provedor '{name}' ainda não está disponível.")
        primary = factory(await self._require_key(name, project_id), model)
        secondary = await self._fallback(project_id, values)
        return FallbackLLMProvider(primary, secondary) if secondary else primary

    async def tts(self, project_id: uuid.UUID) -> TTSProvider:
        """Resolve `voice.provider` (edge|piper|fake) pelo mapa de fábricas; o fake só em dev."""
        resolved = await self._settings.resolve_for("voice", project_id)
        name = str(resolved.values["provider"])
        if name == "fake" and not self._allow_fake:
            raise _not_configured(
                "O provedor de voz 'fake' só existe no perfil de desenvolvimento."
            )
        factory = self._tts_factories.get(name)
        if factory is None:
            raise _not_configured(f"O provedor de voz '{name}' ainda não está disponível.")
        return factory()

    async def aligner(self, project_id: uuid.UUID) -> AlignmentProvider:
        """Resolve `voice.aligner` (whisper|fake); o fake só no perfil dev."""
        resolved = await self._settings.resolve_for("voice", project_id)
        name = str(resolved.values.get("aligner", "whisper"))
        if name == "fake":
            if not self._allow_fake:
                raise _not_configured("O alinhador 'fake' só existe no perfil de desenvolvimento.")
            return FakeAlignmentProvider()
        if name == "whisper":
            return WhisperAligner(model_dir=self._whisper_models_dir)
        raise _not_configured(f"O alinhador '{name}' ainda não está disponível.")

    async def stock(self, project_id: uuid.UUID) -> StockMediaProvider:
        """Pexels quando há chave cadastrada; o fake só no perfil dev."""
        key = await self._find_key("pexels", project_id)
        if key is not None:
            return PexelsProvider(key)
        if self._allow_fake:
            return FakeStockProvider()
        raise _not_configured("Nenhuma chave do Pexels cadastrada.")

    async def _fallback(self, project_id: uuid.UUID, values: dict[str, Any]) -> LLMProvider | None:
        base_url = str(values.get("fallback_base_url") or "")
        if not base_url:
            return None
        key = await self._find_key("openai_compat", project_id)
        if key is None:
            return None
        return OpenAICompatProvider(base_url, key, str(values.get("fallback_model") or ""))

    async def _openai_compat(self, project_id: uuid.UUID, base_url: str, model: str) -> LLMProvider:
        if not base_url:
            raise _not_configured("Informe a URL base do provedor compatível com OpenAI.")
        key = await self._require_key("openai_compat", project_id)
        return OpenAICompatProvider(base_url, key, model)

    async def _find_key(self, provider: str, project_id: uuid.UUID) -> str | None:
        for scope in (ScopeRef("project", project_id), ScopeRef("global", None)):
            for credential in await self._credentials.list_for(scope):
                if credential.provider == provider:
                    return await self._credentials.reveal(credential.id)
        return None

    async def _require_key(self, provider: str, project_id: uuid.UUID) -> str:
        key = await self._find_key(provider, project_id)
        if key is None:
            raise _not_configured(f"Nenhuma chave de API cadastrada para '{provider}'.")
        return key


def provider_rate_key(values: Mapping[str, Any]) -> str:
    """Chave do limitador de uma chamada: `provedor:modelo` (o prefixo é o provedor)."""
    return f"{values['provider']}:{values['model']}"


def apply_limits(values: Mapping[str, Any]) -> None:
    """Põe os limites das Configurações no limitador (que usa o prefixo do rate_key)."""
    LIMITS[str(values["provider"])] = Limits(rpm=values.get("rpm"), rpd=values.get("rpd"))


async def llm_rate_key(session: AsyncSession, project_id: uuid.UUID) -> str:
    """`rate_key` do LLM do projeto; também põe no limitador os rpm/rpd das Configurações."""
    values = (await SettingsService(session).resolve_for("ai", project_id)).values
    apply_limits(values)
    return provider_rate_key(values)


async def load_ai_limits(session: AsyncSession) -> None:
    """No início do processo, `LIMITS` está vazio: carrega os limites de IA de cada projeto.

    Sem isto, jobs já enfileirados antes de um reinício rodariam sem rpm/rpd até alguém chamar
    `apply_limits`.
    """
    service = SettingsService(session)
    for project_id in (await session.execute(select(Project.id))).scalars().all():
        apply_limits((await service.resolve_for("ai", project_id)).values)


def _not_configured(detail: str) -> DomainError:
    return DomainError(
        code="provider.not_configured",
        title="Provedor de IA não configurado",
        status=409,
        detail=detail,
    )

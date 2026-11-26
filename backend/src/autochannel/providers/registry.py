"""Escolhe o adaptador de cada porta a partir das Configurações do projeto, sem if por provedor."""

import uuid
from collections.abc import Callable, Mapping
from contextvars import ContextVar
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.project import Project
from autochannel.domain.errors import DomainError
from autochannel.jobs.ratelimit import LIMITS, Limits
from autochannel.providers.align.fake import FakeAlignmentProvider
from autochannel.providers.align.port import AlignmentProvider
from autochannel.providers.align.whisper import WhisperAligner
from autochannel.providers.image.fake import FakeImageGenProvider
from autochannel.providers.image.gemini_image import GeminiImageProvider
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.fallback import FallbackLLMProvider
from autochannel.providers.llm.gemini import GeminiProvider
from autochannel.providers.llm.openai_compat import OpenAICompatProvider
from autochannel.providers.llm.port import LLMProvider
from autochannel.providers.stock.cache import CachedStockProvider
from autochannel.providers.stock.fake import FakeStockProvider
from autochannel.providers.stock.multi import MultiStockProvider
from autochannel.providers.stock.pexels import PexelsProvider
from autochannel.providers.stock.pixabay import PixabayProvider
from autochannel.providers.stock.port import STOCK_PROVIDER_RATE_KEYS, StockMediaProvider
from autochannel.providers.stock.throttle import ThrottledStockProvider
from autochannel.providers.tts.edge import EdgeTTSProvider
from autochannel.providers.tts.fake import FakeTTSProvider
from autochannel.providers.tts.piper import PiperProvider
from autochannel.providers.tts.port import TTSProvider
from autochannel.providers.video.comfyui import ComfyUIProvider
from autochannel.providers.video.fake import FakeVideoGenProvider
from autochannel.providers.video.veo import VeoConfig, VeoProvider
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
LIMITS.setdefault("pixabay", Limits(rpm=100))
# Gate do JOB de busca de mídia (fila): folgado; a cota de cada banco é aplicada por provedor.
LIMITS.setdefault("stock", Limits(rpm=200))
# OVHcloud AI Endpoints anônimo: 2 req/min por IP e por modelo (docs.ovhcloud.com). Conservador
# também com chave (o limite com chave é maior, mas não é publicado como número fixo).
LIMITS.setdefault("ovh_ai_endpoints", Limits(rpm=2))
# Imagem por IA e vídeo por IA (F3-T09, F3-T22): conservadores e com uma geração por vez. O prefixo
# do `rate_key` é o provedor (`veo:<id da credencial>`, `comfyui:local`, `gemini-image:default`).
LIMITS.setdefault("gemini-image", Limits(rpm=10, concurrency=1))
LIMITS.setdefault("veo", Limits(rpm=2, concurrency=1))
LIMITS.setdefault("comfyui", Limits(concurrency=1))

# Reserva imposta ao job pelo worker (limite local do principal estourado): `llm()` devolve só
# essa reserva, sem tocar no principal. O worker já tirou a ficha do limitador dela. Fica no
# contexto da tarefa do job (cada job roda na própria `asyncio.Task`), então não vaza entre jobs.
forced_reserve: ContextVar[str | None] = ContextVar("forced_reserve", default=None)


@dataclass(frozen=True)
class ReserveSpec:
    """Uma reserva de LLM habilitada e completa (URL, modelo e, se exigida, chave)."""

    name: str  # openai_compat | ovh_ai_endpoints | kilo (prefixo do rate_key e nome do provedor)
    base_url: str
    model: str
    api_key: str

    @property
    def rate_key(self) -> str:
        return f"{self.name}:{self.model}"

    def build(self) -> OpenAICompatProvider:
        return OpenAICompatProvider(self.base_url, self.api_key, self.model, name=self.name)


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
        forced = forced_reserve.get()
        if forced is not None:
            # Limite local do principal estourado: usa só a reserva que o worker reservou.
            for spec in await self.reserve_specs(project_id, values):
                if spec.name == forced:
                    return spec.build()
            raise _not_configured(f"A reserva '{forced}' não está mais disponível.")
        primary = factory(await self._require_key(name, project_id), model)
        reserves = await self._reserves(project_id, values)
        if not reserves:
            return primary
        return FallbackLLMProvider(primary, reserves, switch_on_rate_limit=True)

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

    async def image(self, project_id: uuid.UUID, before_call: Any) -> Any:
        """Imagem por IA (F3-T09): Gemini quando habilitado e com chave; fake só no perfil dev."""
        values = (await self._settings.resolve_for("ai", project_id)).values
        if not values.get("image_enabled"):
            raise _not_configured("A geração de imagem por IA está desligada nas Configurações.")
        if not values.get("image_model"):
            raise _not_configured("Informe o modelo de imagem nas Configurações de IA.")
        key = await self._find_key("gemini", project_id)
        if key is not None:
            return GeminiImageProvider(
                key,
                str(values["image_model"]),
                price_usd=Decimal(str(values["image_price_usd"])),
                before_call=before_call,
            )
        if self._allow_fake:
            return FakeImageGenProvider()
        raise _not_configured("Nenhuma chave do Gemini cadastrada para gerar imagens.")

    async def video_gen(self, project_id: uuid.UUID, name: str | None) -> Any:
        """Vídeo por IA: a escolha da cena vence; senão o primeiro preferido do projeto (F3-T22).

        Sem adaptador disponível para o nome, devolve `None` (a cena cai para stock).
        """
        values = (await self._settings.resolve_for("video_gen", project_id)).values
        if not values.get("enabled"):
            raise _not_configured("O vídeo por IA está desligado nas Configurações.")
        choice = name or next(iter(values.get("preferred") or []), None)
        if choice == "fake" and self._allow_fake:
            return FakeVideoGenProvider()
        if choice == "comfyui":
            comfy = values.get("comfyui") or {}
            return ComfyUIProvider(
                str(comfy.get("url", "http://127.0.0.1:8188")),
                str(comfy.get("workflow", "wan22_5b_t2v@v1")),
                allow_remote=bool(comfy.get("allow_remote", False)),
            )
        if choice == "veo":
            key = await self._find_key("gemini", project_id)
            if key is None:
                raise _not_configured("Cadastre a chave do Gemini para usar o Veo.")
            veo = values.get("veo") or {}
            return VeoProvider(
                key,
                VeoConfig(
                    model=str(veo.get("model", "")),
                    clip_seconds=int(veo.get("clip_seconds", 5)),
                    price_per_second_usd=float(veo.get("price_per_second_usd", 0.05)),
                    aspect=str(veo.get("aspect", "16:9")),
                    max_seconds_per_production=int(veo.get("max_seconds_per_production", 10)),
                ),
            )
        return None

    async def stock(
        self,
        project_id: uuid.UUID,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> StockMediaProvider:
        """Pexels e Pixabay (os que tiverem chave), juntos, na ordem de `video.stock_order`.

        Com `session_factory`, cada provedor passa pelo limitador da própria cota. O fake só
        entra no perfil dev (F3-T09).
        """
        keys = {
            "pexels": await self._find_key("pexels", project_id),
            "pixabay": await self._find_key("pixabay", project_id),
        }
        video = (await self._settings.resolve_for("video", project_id)).values
        order = [str(n) for n in video.get("stock_order") or []]
        found = {name: key for name, key in keys.items() if key is not None}
        providers: list[StockMediaProvider] = []
        for name in sorted(found, key=_order_index(order)):
            api_key = found[name]
            provider: StockMediaProvider = (
                PexelsProvider(api_key) if name == "pexels" else PixabayProvider(api_key)
            )
            if session_factory is not None:
                provider = ThrottledStockProvider(
                    provider, STOCK_PROVIDER_RATE_KEYS[name], session_factory, clock=utcnow
                )
            providers.append(
                CachedStockProvider(provider, clock=utcnow, session_factory=session_factory)
            )
        if len(providers) > 1:
            return MultiStockProvider(providers)
        if providers:
            return providers[0]
        if self._allow_fake:
            return FakeStockProvider()
        raise _not_configured("Nenhuma chave de banco de mídia cadastrada (Pexels ou Pixabay).")

    async def reserve_specs(
        self, project_id: uuid.UUID, values: Mapping[str, Any]
    ) -> list[ReserveSpec]:
        """Reservas em ordem: a própria (com chave), depois OVHcloud e Kilo (chave opcional)."""
        specs: list[ReserveSpec] = []
        base_url = str(values.get("fallback_base_url") or "")
        key = await self._find_key("openai_compat", project_id)
        if base_url and key is not None:
            specs.append(
                ReserveSpec("openai_compat", base_url, str(values.get("fallback_model") or ""), key)
            )
        for prefix, provider in (("reserve_ovh", "ovh_ai_endpoints"), ("reserve_kilo", "kilo")):
            url = str(values.get(f"{prefix}_base_url") or "")
            model = str(values.get(f"{prefix}_model") or "")
            if not (values.get(f"{prefix}_enabled") and url and model):
                continue
            specs.append(
                ReserveSpec(provider, url, model, await self._find_key(provider, project_id) or "")
            )
        return specs

    async def _reserves(
        self, project_id: uuid.UUID, values: Mapping[str, Any]
    ) -> list[LLMProvider]:
        return [spec.build() for spec in await self.reserve_specs(project_id, values)]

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


async def video_rate_key(session: AsyncSession, project_id: uuid.UUID, provider: str) -> str | None:
    """`rate_key` de um job de vídeo por IA: `veo:<credencial>` ou `comfyui:local` (sem limite
    para outros nomes). O Veo usa a chave `gemini`; o limite vale por credencial, não por projeto.
    """
    if provider == "comfyui":
        return "comfyui:local"
    if provider != "veo":
        return None
    from autochannel.db.models.credential import Credential

    for scope_type, scope_id in (("project", project_id), ("global", None)):
        statement = select(Credential.id).where(
            Credential.provider == "gemini",
            Credential.scope_type == scope_type,
            Credential.scope_id.is_(None) if scope_id is None else Credential.scope_id == scope_id,
        )
        credential_id = await session.scalar(statement.order_by(Credential.created_at).limit(1))
        if credential_id is not None:
            return f"veo:{credential_id}"
    return "veo:none"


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


def _order_index(order: list[str]) -> Callable[[str], int]:
    return lambda name: order.index(name) if name in order else len(order)

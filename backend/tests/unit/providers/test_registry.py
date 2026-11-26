import uuid
from dataclasses import dataclass
from typing import Any

import pytest

from autochannel.domain.errors import DomainError
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.fallback import FallbackLLMProvider
from autochannel.providers.llm.gemini import GeminiProvider
from autochannel.providers.registry import ProviderRegistry
from autochannel.secrets.service import ScopeRef
from autochannel.settings.resolver import ResolvedSettings


@dataclass
class _Cred:
    id: uuid.UUID
    provider: str


class FakeCredentials:
    def __init__(self, creds: dict[str, list[_Cred]], secrets: dict[uuid.UUID, str]) -> None:
        self._creds = creds  # chave: scope_type
        self._secrets = secrets

    async def list_for(self, scope: ScopeRef) -> list[_Cred]:
        return self._creds.get(scope.scope_type, [])

    async def reveal(self, credential_id: uuid.UUID) -> str:
        return self._secrets[credential_id]


class FakeSettings:
    def __init__(self, values: dict[str, Any]) -> None:
        self._values = values

    async def resolve_for(
        self, namespace: str, project_id: uuid.UUID | None = None, **_: Any
    ) -> ResolvedSettings:
        assert namespace in ("ai", "video")
        return ResolvedSettings(values=self._values if namespace == "ai" else {})


def _registry(creds: Any, settings: Any, *, allow_fake: bool) -> ProviderRegistry:
    """Os fakes imitam só os métodos usados; o registro os recebe como serviços reais."""
    return ProviderRegistry(creds, settings, allow_fake=allow_fake)


PROJECT = uuid.uuid4()
AI = {"provider": "gemini", "model": "gemini-test", "temperature": 0.7}


async def test_gemini_uses_project_key_first() -> None:
    project_cred = uuid.uuid4()
    creds = FakeCredentials(
        {"project": [_Cred(project_cred, "gemini")], "global": [_Cred(uuid.uuid4(), "gemini")]},
        {project_cred: "test-key-0000"},
    )
    registry = _registry(creds, FakeSettings(AI), allow_fake=False)
    provider = await registry.llm(PROJECT)
    assert isinstance(provider, GeminiProvider)
    assert provider.model == "gemini-test"


async def test_gemini_without_key_is_409() -> None:
    registry = _registry(
        FakeCredentials({}, {}),
        FakeSettings(AI),
        allow_fake=False,
    )
    with pytest.raises(DomainError) as info:
        await registry.llm(PROJECT)
    assert info.value.code == "provider.not_configured"
    assert info.value.status == 409


async def test_fake_provider_only_when_allowed() -> None:
    settings = FakeSettings({**AI, "provider": "fake"})
    allowed = _registry(FakeCredentials({}, {}), settings, allow_fake=True)
    assert isinstance(await allowed.llm(PROJECT), FakeLLMProvider)

    denied = _registry(FakeCredentials({}, {}), settings, allow_fake=False)
    with pytest.raises(DomainError):
        await denied.llm(PROJECT)


async def test_fallback_wraps_gemini_when_openai_compat_is_configured() -> None:
    creds: Any = FakeCredentials(
        {
            "project": [_Cred(uuid.uuid4(), "gemini"), _Cred(uuid.uuid4(), "openai_compat")],
            "global": [],
        },
        {},
    )
    secrets = {c.id: "test-key-0000" for c in creds._creds["project"]}
    creds._secrets = secrets
    values = {**AI, "fallback_base_url": "https://api.example.test/v1", "fallback_model": "m"}
    provider = await _registry(creds, FakeSettings(values), allow_fake=False).llm(PROJECT)
    assert isinstance(provider, FallbackLLMProvider)


async def test_gemini_alone_without_fallback_url() -> None:
    creds: Any = FakeCredentials({"project": [_Cred(uuid.uuid4(), "gemini")]}, {})
    creds._secrets = {c.id: "test-key-0000" for c in creds._creds["project"]}
    provider = await _registry(creds, FakeSettings(AI), allow_fake=False).llm(PROJECT)
    assert isinstance(provider, GeminiProvider)


async def test_stock_uses_pexels_when_a_key_exists() -> None:
    from autochannel.providers.stock.cache import CachedStockProvider
    from autochannel.providers.stock.pexels import PexelsProvider

    pexels_id = uuid.uuid4()
    creds: Any = FakeCredentials({"project": [_Cred(pexels_id, "pexels")]}, {pexels_id: "k-0000"})
    provider = await _registry(creds, FakeSettings(AI), allow_fake=False).stock(PROJECT)
    # a busca vem em cache de 24 h (exigência do Pixabay), por cima do provedor real
    assert isinstance(provider, CachedStockProvider)
    assert isinstance(provider.inner, PexelsProvider)


async def test_stock_falls_back_to_fake_only_in_dev() -> None:
    from autochannel.providers.stock.fake import FakeStockProvider

    creds: Any = FakeCredentials({}, {})
    dev = await _registry(creds, FakeSettings(AI), allow_fake=True).stock(PROJECT)
    assert isinstance(dev, FakeStockProvider)
    with pytest.raises(DomainError):
        await _registry(creds, FakeSettings(AI), allow_fake=False).stock(PROJECT)


class _StockSettings:
    def __init__(self, order: list[str]) -> None:
        self._order = order

    async def resolve_for(
        self, namespace: str, project_id: uuid.UUID | None = None, **_: Any
    ) -> ResolvedSettings:
        return ResolvedSettings(values={"stock_order": self._order})


async def test_stock_order_setting_orders_the_providers() -> None:
    from autochannel.providers.stock.multi import MultiStockProvider

    ids = {"pexels": uuid.uuid4(), "pixabay": uuid.uuid4()}
    creds: Any = FakeCredentials(
        {"project": [_Cred(i, n) for n, i in ids.items()]}, {i: "k-0000" for i in ids.values()}
    )
    for order in (["pexels", "pixabay"], ["pixabay", "pexels"]):
        provider = await _registry(creds, _StockSettings(order), allow_fake=False).stock(PROJECT)
        assert isinstance(provider, MultiStockProvider)
        assert [p.name for p in provider.providers] == order


def test_video_settings_default_stock_order() -> None:
    from autochannel.settings.schemas import VideoSettings

    assert VideoSettings().stock_order == ["pexels", "pixabay"]


class VoiceSettingsFake:
    def __init__(self, provider: str) -> None:
        self._provider = provider

    async def resolve_for(
        self, namespace: str, project_id: uuid.UUID | None = None, **_: Any
    ) -> ResolvedSettings:
        assert namespace == "voice"
        return ResolvedSettings(values={"provider": self._provider, "voice": "", "speed": 1.0})


@pytest.mark.parametrize(("name", "expected"), [("edge", "edge"), ("piper", "piper")])
async def test_tts_resolves_provider_by_setting(name: str, expected: str) -> None:
    registry = _registry(FakeCredentials({}, {}), VoiceSettingsFake(name), allow_fake=False)
    assert (await registry.tts(PROJECT)).name == expected


async def test_tts_fake_only_when_allowed() -> None:
    settings = VoiceSettingsFake("fake")
    assert (
        await _registry(FakeCredentials({}, {}), settings, allow_fake=True).tts(PROJECT)
    ).name == "fake"
    with pytest.raises(DomainError):
        await _registry(FakeCredentials({}, {}), settings, allow_fake=False).tts(PROJECT)


async def test_tts_unknown_provider_is_409() -> None:
    registry = _registry(FakeCredentials({}, {}), VoiceSettingsFake("nope"), allow_fake=True)
    with pytest.raises(DomainError) as info:
        await registry.tts(PROJECT)
    assert info.value.status == 409


async def test_default_reserves_ovh_anonymous_then_kilo_only_when_enabled() -> None:
    from autochannel.providers.llm.openai_compat import OpenAICompatProvider
    from autochannel.settings.schemas import AiSettings

    creds: Any = FakeCredentials({"project": [_Cred(uuid.uuid4(), "gemini")]}, {})
    creds._secrets = {c.id: "test-key-0000" for c in creds._creds["project"]}
    defaults = AiSettings().model_dump()

    provider = await _registry(creds, FakeSettings({**AI, **defaults}), allow_fake=False).llm(
        PROJECT
    )
    assert isinstance(provider, FallbackLLMProvider)
    assert [r.name for r in provider._reserves] == ["ovh_ai_endpoints"]  # Kilo vem desligado
    ovh = provider._reserves[0]
    assert isinstance(ovh, OpenAICompatProvider)
    assert "authorization" not in {k.lower() for k in ovh._client.headers}  # anônimo

    kilo_on = {**AI, **defaults, "reserve_kilo_enabled": True, "reserve_kilo_model": "m:free"}
    provider = await _registry(creds, FakeSettings(kilo_on), allow_fake=False).llm(PROJECT)
    assert isinstance(provider, FallbackLLMProvider)
    assert [r.name for r in provider._reserves] == ["ovh_ai_endpoints", "kilo"]


def test_ai_defaults_have_conservative_local_limits() -> None:
    from autochannel.settings.schemas import AiSettings

    defaults = AiSettings()
    assert defaults.rpm == 5
    assert defaults.rpd == 100
    assert defaults.reserve_ovh_enabled is True
    assert defaults.reserve_kilo_enabled is False

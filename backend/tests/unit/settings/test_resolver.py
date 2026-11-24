import pytest

from autochannel.domain.errors import DomainError
from autochannel.settings.registry import REGISTRY, Scope
from autochannel.settings.resolver import resolve

AI = REGISTRY["ai"]


def test_without_layers_uses_system_defaults() -> None:
    result = resolve(AI, {})

    assert result.values == {
        "provider": "gemini",
        "model": "gemini-flash-latest",
        "temperature": 0.7,
        "rpm": 5,
        "rpd": 100,
        "fallback_base_url": "",
        "fallback_model": "",
        "reserve_ovh_enabled": True,
        "reserve_ovh_base_url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1",
        "reserve_ovh_model": "gpt-oss-120b",
        "reserve_kilo_enabled": False,
        "reserve_kilo_base_url": "https://ai-gateway.kilo.ai/api/v1",
        "reserve_kilo_model": "",
        "image_enabled": False,
        "image_model": "",
        "image_price_usd": 0.04,
    }
    assert set(result.origins.values()) == {"system"}


def test_layers_win_field_by_field_with_origin() -> None:
    result = resolve(
        AI,
        {Scope.GLOBAL: {"temperature": 0.5}, Scope.PROJECT: {"model": "x"}},
    )

    assert result.values["temperature"] == 0.5
    assert result.origins["temperature"] == "global"
    assert result.values["model"] == "x"
    assert result.origins["model"] == "project"
    assert result.origins["provider"] == "system"


def test_production_overrides_everything_below() -> None:
    result = resolve(
        AI,
        {
            Scope.GLOBAL: {"temperature": 0.5},
            Scope.PROJECT: {"model": "x"},
            Scope.PRODUCTION: {"temperature": 0.9},
        },
    )

    assert result.values["temperature"] == 0.9
    assert result.origins["temperature"] == "production"


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(DomainError) as info:
        resolve(AI, {Scope.GLOBAL: {"campo_inexistente": 1}})

    assert info.value.code == "setting.unknown_field"
    assert info.value.status == 422

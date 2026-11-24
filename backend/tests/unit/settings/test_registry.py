from decimal import Decimal

import pytest
from pydantic import ValidationError

from autochannel.settings.registry import REGISTRY, Scope
from autochannel.settings.schemas import RevenueSettings


def test_video_gen_accepts_only_global_and_project() -> None:
    assert REGISTRY["video_gen"].scopes == {Scope.GLOBAL, Scope.PROJECT}


def test_render_accepts_only_global() -> None:
    assert REGISTRY["render"].scopes == {Scope.GLOBAL}


def test_ai_accepts_all_scopes() -> None:
    assert REGISTRY["ai"].scopes == {Scope.GLOBAL, Scope.PROJECT, Scope.PRODUCTION}


def test_all_namespaces_are_registered() -> None:
    assert set(REGISTRY) == {
        "ai",
        "voice",
        "video",
        "video_gen",
        "render",
        "storage",
        "schedule",
        "audio",
        "strategy",
        "revenue",
    }


def test_revenue_accepts_global_and_project() -> None:
    assert REGISTRY["revenue"].scopes == {Scope.GLOBAL, Scope.PROJECT}


def test_revenue_defaults_to_usd_without_rate() -> None:
    settings = RevenueSettings()
    assert settings.display_currency == "USD"
    assert settings.default_fx_rate is None


def test_revenue_rate_is_decimal_and_positive() -> None:
    settings = RevenueSettings.model_validate(
        {"display_currency": "BRL", "default_fx_rate": "5.25"}
    )
    assert settings.default_fx_rate == Decimal("5.25")
    with pytest.raises(ValidationError):
        RevenueSettings.model_validate({"default_fx_rate": "0"})


def test_revenue_rejects_unknown_currency_and_keys() -> None:
    with pytest.raises(ValidationError):
        RevenueSettings.model_validate({"display_currency": "EUR"})
    with pytest.raises(ValidationError):
        RevenueSettings.model_validate({"unknown": 1})

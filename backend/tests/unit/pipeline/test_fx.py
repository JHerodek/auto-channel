"""Conversão de moeda pela taxa informada (F4-T12, passo 1): função pura, valores fixos."""

from decimal import Decimal

import pytest

from autochannel.domain.errors import DomainError
from autochannel.pipeline.fx import to_usd


def test_brl_with_user_rate_converts_to_usd() -> None:
    assert to_usd(Decimal("50.00"), "BRL", Decimal("5.00")) == Decimal("10.0000")


def test_usd_needs_no_rate() -> None:
    assert to_usd(Decimal("12.5"), "USD", None) == Decimal("12.5000")


def test_currency_code_is_case_insensitive() -> None:
    assert to_usd(Decimal("50"), "brl", Decimal("5")) == Decimal("10.0000")


def test_result_has_four_decimal_places_half_even() -> None:
    # 1 / 3 = 0,33333... -> 0,3333 ; 2 / 3 = 0,66666... -> 0,6667
    assert to_usd(Decimal("1"), "EUR", Decimal("3")) == Decimal("0.3333")
    assert to_usd(Decimal("2"), "EUR", Decimal("3")) == Decimal("0.6667")
    # meio exato vai para o par: 0,00005 -> 0,0000 ; 0,00015 -> 0,0002
    assert to_usd(Decimal("0.00005"), "USD", None) == Decimal("0.0000")
    assert to_usd(Decimal("0.00015"), "USD", None) == Decimal("0.0002")


def test_missing_rate_for_foreign_currency_is_error() -> None:
    with pytest.raises(DomainError) as info:
        to_usd(Decimal("10"), "EUR", None)
    assert info.value.code == "fx.rate_required"
    assert info.value.status == 422


@pytest.mark.parametrize("rate", [Decimal("0"), Decimal("-5")])
def test_non_positive_rate_is_error(rate: Decimal) -> None:
    with pytest.raises(DomainError) as info:
        to_usd(Decimal("10"), "BRL", rate)
    assert info.value.code == "fx.rate_required"

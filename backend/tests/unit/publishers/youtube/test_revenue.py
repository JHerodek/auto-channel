"""Cliente de receita (F4-T10) com `httpx.MockTransport`: nenhuma rede real, valores inventados."""

# ruff: noqa: S106  (tokens de teste inventados, prefixo `test-`)

from datetime import date
from decimal import Decimal
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.youtube import revenue as yt
from autochannel.publishers.youtube.analytics import AnalyticsAuth

# Cassete de exemplo (ficha F4-T10): valores fictícios.
CASSETTE: dict[str, Any] = {
    "columnHeaders": [
        {"name": "day"},
        {"name": "estimatedRevenue"},
        {"name": "estimatedAdRevenue"},
        {"name": "estimatedRedPartnerRevenue"},
    ],
    "rows": [
        ["2026-12-07", 1.23, 1.1, 0.05],
        ["2026-12-08", 0.98, 0.9, 0.0],
    ],
}


def _transport(status: int, body: dict[str, Any] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body if body is not None else {})

    return httpx.MockTransport(handler)


def test_parse_daily_cassette_gives_two_days_in_decimal() -> None:
    days = yt.parse_daily(CASSETTE)

    assert days == [
        yt.DailyRevenue(
            day=date(2026, 12, 7),
            total=Decimal("1.23"),
            ads=Decimal("1.1"),
            premium=Decimal("0.05"),
        ),
        yt.DailyRevenue(
            day=date(2026, 12, 8),
            total=Decimal("0.98"),
            ads=Decimal("0.9"),
            premium=Decimal("0.0"),
        ),
    ]
    assert all(isinstance(day.total, Decimal) for day in days)


def test_parse_daily_maps_by_column_name_and_ignores_new_columns() -> None:
    payload = {
        "columnHeaders": [
            {"name": "estimatedAdRevenue"},
            {"name": "colunaNova"},
            {"name": "day"},
            {"name": "estimatedRevenue"},
        ],
        "rows": [[2.5, "x", "2026-12-07", 3.0]],
    }

    assert yt.parse_daily(payload) == [
        yt.DailyRevenue(
            day=date(2026, 12, 7),
            total=Decimal("3.0"),
            ads=Decimal("2.5"),
            premium=Decimal("0"),
        )
    ]


def test_parse_daily_without_rows_or_day_column_is_empty() -> None:
    assert yt.parse_daily({"columnHeaders": [{"name": "day"}], "rows": []}) == []
    assert yt.parse_daily({"columnHeaders": [{"name": "estimatedRevenue"}]}) == []


def test_daily_params_ask_only_for_the_usable_metrics() -> None:
    params = yt.daily_params(date(2026, 12, 7), date(2026, 12, 9))

    assert params == {
        "ids": "channel==MINE",
        "startDate": "2026-12-07",
        "endDate": "2026-12-09",
        "dimensions": "day",
        "metrics": "estimatedRevenue,estimatedAdRevenue,estimatedRedPartnerRevenue",
        "currency": "USD",
    }


async def test_fetch_sends_bearer_and_returns_parsed_days() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=CASSETTE)

    result = await yt.fetch_daily_revenue(
        AnalyticsAuth(token="test-token-0000", renew=None),
        date(2026, 12, 7),
        date(2026, 12, 8),
        transport=httpx.MockTransport(handler),
    )

    assert isinstance(result, list)
    assert len(result) == 2
    assert seen[0].headers["Authorization"] == "Bearer test-token-0000"
    assert seen[0].url.params["dimensions"] == "day"


async def test_403_means_not_monetized_not_error() -> None:
    result = await yt.fetch_daily_revenue(
        AnalyticsAuth(token="test-token-0000", renew=None),
        date(2026, 12, 7),
        date(2026, 12, 8),
        transport=_transport(403, {"error": {"reason": "forbidden"}}),
    )

    assert isinstance(result, yt.NotMonetized)


async def test_403_without_reason_or_with_other_reason_is_not_monetized() -> None:
    bodies: list[Any] = [
        None,
        {"error": {"errors": [{"reason": "forbidden"}], "code": 403}},
        {"error": "forbidden"},
    ]
    for body in bodies:
        result = await yt.fetch_daily_revenue(
            AnalyticsAuth(token="test-token-0000", renew=None),
            date(2026, 12, 7),
            date(2026, 12, 8),
            transport=httpx.MockTransport(lambda request, body=body: _raw(body)),
        )
        assert isinstance(result, yt.NotMonetized), body


async def test_403_for_quota_or_rate_limit_is_retryable_not_not_monetized() -> None:
    for reason in (
        "quotaExceeded",
        "rateLimitExceeded",
        "userRateLimitExceeded",
        "dailyLimitExceeded",
    ):
        with pytest.raises(RetryableError):
            await yt.fetch_daily_revenue(
                AnalyticsAuth(token="test-token-0000", renew=None),
                date(2026, 12, 7),
                date(2026, 12, 8),
                transport=_transport(403, {"error": {"errors": [{"reason": reason}], "code": 403}}),
            )


async def test_403_with_non_json_body_is_not_monetized() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, content=b"<html>proxy</html>")

    result = await yt.fetch_daily_revenue(
        AnalyticsAuth(token="test-token-0000", renew=None),
        date(2026, 12, 7),
        date(2026, 12, 8),
        transport=httpx.MockTransport(handler),
    )
    assert isinstance(result, yt.NotMonetized)


async def test_403_insufficient_permissions_asks_for_reconnection() -> None:
    bodies: list[Any] = [
        {"error": {"errors": [{"reason": "insufficientPermissions"}], "code": 403}},
        {"error": {"reason": "insufficientPermissions"}},
        {"error": "insufficientPermissions"},
    ]
    for body in bodies:
        with pytest.raises(PermanentError) as info:
            await yt.fetch_daily_revenue(
                AnalyticsAuth(token="test-token-0000", renew=None),
                date(2026, 12, 7),
                date(2026, 12, 8),
                transport=_transport(403, body),
            )
        assert info.value.code == "youtube.analytics_scope_missing", body


def _raw(body: Any) -> httpx.Response:
    if body is None:
        return httpx.Response(403)
    return httpx.Response(403, json=body)


async def test_401_renews_the_token_once_then_succeeds() -> None:
    tokens: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        tokens.append(request.headers["Authorization"])
        if len(tokens) == 1:
            return httpx.Response(401)
        return httpx.Response(200, json=CASSETTE)

    async def renew() -> str:
        return "test-token-novo"

    result = await yt.fetch_daily_revenue(
        AnalyticsAuth(token="test-token-velho", renew=renew),
        date(2026, 12, 7),
        date(2026, 12, 8),
        transport=httpx.MockTransport(handler),
    )

    assert isinstance(result, list)
    assert tokens == ["Bearer test-token-velho", "Bearer test-token-novo"]


async def test_401_without_renew_is_permanent() -> None:
    with pytest.raises(PermanentError) as info:
        await yt.fetch_daily_revenue(
            AnalyticsAuth(token="test-token-0000", renew=None),
            date(2026, 12, 7),
            date(2026, 12, 8),
            transport=_transport(401),
        )
    assert info.value.code == "youtube.revenue_auth"


async def test_429_and_5xx_are_retryable() -> None:
    for status in (429, 503):
        with pytest.raises(RetryableError):
            await yt.fetch_daily_revenue(
                AnalyticsAuth(token="test-token-0000", renew=None),
                date(2026, 12, 7),
                date(2026, 12, 8),
                transport=_transport(status),
            )


async def test_400_is_permanent_and_carries_no_payload() -> None:
    with pytest.raises(PermanentError) as info:
        await yt.fetch_daily_revenue(
            AnalyticsAuth(token="test-token-0000", renew=None),
            date(2026, 12, 7),
            date(2026, 12, 8),
            transport=_transport(400, {"error": {"reason": "badRequest"}}),
        )
    assert info.value.code == "youtube.revenue_rejected"
    assert "badRequest" not in str(info.value)


async def test_network_error_is_retryable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("falha simulada")

    with pytest.raises(RetryableError) as info:
        await yt.fetch_daily_revenue(
            AnalyticsAuth(token="test-token-0000", renew=None),
            date(2026, 12, 7),
            date(2026, 12, 8),
            transport=httpx.MockTransport(handler),
        )
    assert info.value.code == "youtube.revenue_network"

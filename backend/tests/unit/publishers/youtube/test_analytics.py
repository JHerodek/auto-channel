from datetime import date
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.youtube.analytics import (
    CORE_METRICS,
    parse_rows,
    parse_summary,
    query_rows,
)
from autochannel.publishers.youtube.upload import UploadAuth

START = date(2026, 12, 1)
END = date(2026, 12, 8)


def _client(handler: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _auth(current: str = "tok-1", renewed: str | None = None) -> UploadAuth:
    async def renew() -> str:
        if renewed is None:
            raise AssertionError("não deveria renovar")
        return renewed

    return UploadAuth(token=current, renew=renew)


def _ok(columns: list[str], rows: list[list[Any]]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "columnHeaders": [{"name": name} for name in columns],
            "rows": rows,
        },
    )


def test_parse_rows_maps_values_by_column_name_not_position() -> None:
    payload = {
        "columnHeaders": [{"name": "estimatedMinutesWatched"}, {"name": "views"}],
        "rows": [[3110, 1240]],
    }
    assert parse_rows(payload) == [{"estimatedMinutesWatched": 3110, "views": 1240}]


def test_parse_rows_ignores_unexpected_columns_without_raising() -> None:
    payload = {
        "columnHeaders": [{"name": "views"}, {"name": "coluna_nova"}],
        "rows": [[10, "x"]],
    }
    assert parse_summary(payload) == {"views": 10, "coluna_nova": "x"}


def test_parse_summary_without_rows_is_empty() -> None:
    assert parse_summary({"columnHeaders": [{"name": "views"}]}) == {}
    assert parse_summary({"columnHeaders": [{"name": "views"}], "rows": []}) == {}


async def test_query_sends_channel_ids_dates_and_metrics() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _ok(["views"], [[1240]])

    async with _client(handler) as client:
        rows = await query_rows(
            client, _auth(), metrics=CORE_METRICS, start=START, end=END, filters="video==vid-1"
        )

    assert rows == [{"views": 1240}]
    params = seen[0].url.params
    assert params["ids"] == "channel==MINE"
    assert params["startDate"] == "2026-12-01"
    assert params["endDate"] == "2026-12-08"
    assert params["filters"] == "video==vid-1"
    assert "views" in params["metrics"].split(",")
    assert seen[0].headers["Authorization"] == "Bearer tok-1"


async def test_query_without_rows_returns_empty_list() -> None:
    async with _client(lambda request: httpx.Response(200, json={"columnHeaders": []})) as client:
        rows = await query_rows(client, _auth(), metrics=("views",), start=START, end=END)
    assert rows == []


async def test_403_insufficient_permissions_asks_for_reconnection() -> None:
    body = {"error": {"errors": [{"reason": "insufficientPermissions"}]}}

    async with _client(lambda request: httpx.Response(403, json=body)) as client:
        with pytest.raises(PermanentError) as info:
            await query_rows(client, _auth(), metrics=("views",), start=START, end=END)

    assert info.value.code == "youtube.analytics_scope_missing"


async def test_429_is_retryable_rate_limit() -> None:
    async with _client(lambda request: httpx.Response(429)) as client:
        with pytest.raises(RetryableError) as info:
            await query_rows(client, _auth(), metrics=("views",), start=START, end=END)

    assert info.value.code == "youtube.analytics_rate_limited"


async def test_401_renews_the_token_once_and_retries() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.headers["Authorization"])
        if request.headers["Authorization"] == "Bearer tok-velho":
            return httpx.Response(401)
        return _ok(["views"], [[7]])

    async with _client(handler) as client:
        rows = await query_rows(
            client,
            _auth("tok-velho", renewed="tok-novo"),
            metrics=("views",),
            start=START,
            end=END,
        )

    assert rows == [{"views": 7}]
    assert calls == ["Bearer tok-velho", "Bearer tok-novo"]


async def test_401_twice_is_permanent_auth_error() -> None:
    async with _client(lambda request: httpx.Response(401)) as client:
        with pytest.raises(PermanentError) as info:
            await query_rows(
                client, _auth("tok-1", renewed="tok-2"), metrics=("views",), start=START, end=END
            )

    assert info.value.code == "youtube.analytics_auth"

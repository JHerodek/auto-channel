"""Cliente do YouTube Analytics (F4-T01) com `httpx.MockTransport`: nenhuma rede real."""

# ruff: noqa: S106  (tokens de teste inventados, prefixo `test-`)

import json
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.youtube import analytics as yt


def _transport(status: int, body: dict[str, Any] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json=body or {})

    return httpx.MockTransport(handler)


def test_parse_rows_maps_by_column_name_not_position() -> None:
    payload = {
        "columnHeaders": [{"name": "estimatedMinutesWatched"}, {"name": "views"}],
        "rows": [[3110, 1240]],
    }
    assert yt.parse_rows(payload) == {"estimatedMinutesWatched": 3110.0, "views": 1240.0}


def test_parse_rows_ignores_unknown_columns_and_empty_rows() -> None:
    payload = {
        "columnHeaders": [{"name": "views"}, {"name": "colunaNova"}],
        "rows": [[10, 99]],
    }
    assert yt.parse_rows(payload) == {"views": 10.0, "colunaNova": 99.0}
    assert yt.parse_rows({"columnHeaders": [{"name": "views"}]}) == {}


def test_parse_series_reads_ratio_and_retention() -> None:
    payload = {
        "columnHeaders": [{"name": "elapsedVideoTimeRatio"}, {"name": "audienceWatchRatio"}],
        "rows": [[0.01, 0.98], [0.02, 0.91]],
    }
    assert yt.parse_series(payload, "elapsedVideoTimeRatio", "audienceWatchRatio") == [
        (0.01, 0.98),
        (0.02, 0.91),
    ]


async def test_query_sends_bearer_and_returns_json() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"columnHeaders": [], "rows": []})

    auth = yt.AnalyticsAuth(token="test-token-0000", renew=None)
    params = yt.video_params("vid123", "2026-12-01", "2026-12-08", yt.CHANNEL_METRICS, "video")
    body = await yt.query_report(auth, params, transport=httpx.MockTransport(handler))
    assert body == {"columnHeaders": [], "rows": []}
    assert seen[0].headers["Authorization"] == "Bearer test-token-0000"
    assert seen[0].url.params["ids"] == "channel==MINE"
    assert seen[0].url.params["filters"] == "video==vid123"


async def test_403_is_permanent_and_asks_for_reconnection() -> None:
    auth = yt.AnalyticsAuth(token="test-token-0000", renew=None)
    with pytest.raises(PermanentError) as info:
        await yt.query_report(
            auth, {}, transport=_transport(403, {"error": "insufficientPermissions"})
        )
    assert info.value.code == "youtube.analytics_scope_missing"


async def test_403_for_quota_is_retryable_not_a_reconnection_request() -> None:
    auth = yt.AnalyticsAuth(token="test-token-0000", renew=None)
    for reason in ("quotaExceeded", "rateLimitExceeded", "userRateLimitExceeded"):
        body = {"error": {"errors": [{"reason": reason}], "code": 403}}
        with pytest.raises(RetryableError) as info:
            await yt.query_report(auth, {}, transport=_transport(403, body))
        assert info.value.code == "youtube.analytics_quota"


async def test_429_is_retryable() -> None:
    auth = yt.AnalyticsAuth(token="test-token-0000", renew=None)
    with pytest.raises(RetryableError) as info:
        await yt.query_report(auth, {}, transport=_transport(429))
    assert info.value.code == "youtube.analytics_unavailable"


async def test_401_renews_the_token_once_and_retries() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.headers["Authorization"])
        if request.headers["Authorization"] == "Bearer test-old-0000":
            return httpx.Response(401, json={})
        return httpx.Response(200, json={"rows": [[7]], "columnHeaders": [{"name": "views"}]})

    async def renew() -> str:
        return "test-new-0000"

    auth = yt.AnalyticsAuth(token="test-old-0000", renew=renew)
    body = await yt.query_report(auth, {}, transport=httpx.MockTransport(handler))
    assert body["rows"] == [[7]]
    assert calls == ["Bearer test-old-0000", "Bearer test-new-0000"]


def test_fixture_response_round_trips_through_json() -> None:
    # Cassete sintético (sem segredos), no formato documentado pela API.
    raw = (
        '{"columnHeaders":[{"name":"views"},{"name":"estimatedMinutesWatched"}],'
        '"rows":[[1240, 3110]]}'
    )
    assert yt.parse_rows(json.loads(raw)) == {"views": 1240.0, "estimatedMinutesWatched": 3110.0}


def test_channel_totals_params_have_no_dimensions() -> None:
    params = yt.channel_totals_params("2025-11-24", "2026-11-24")
    assert "dimensions" not in params
    assert params["ids"] == "channel==MINE"
    assert params["metrics"] == "subscribersGained,subscribersLost,estimatedMinutesWatched"


async def test_fetch_subscriber_count_reads_statistics() -> None:
    body = {"items": [{"statistics": {"subscriberCount": "640"}}]}
    assert await yt.fetch_subscriber_count("test-token", transport=_transport(200, body)) == 640


async def test_fetch_subscriber_count_none_when_hidden() -> None:
    body = {"items": [{"statistics": {"hiddenSubscriberCount": True}}]}
    assert await yt.fetch_subscriber_count("test-token", transport=_transport(200, body)) is None


async def test_fetch_subscriber_count_401_is_permanent() -> None:
    with pytest.raises(PermanentError):
        await yt.fetch_subscriber_count("test-token", transport=_transport(401))


async def test_fetch_subscriber_count_429_is_retryable() -> None:
    with pytest.raises(RetryableError):
        await yt.fetch_subscriber_count("test-token", transport=_transport(429))

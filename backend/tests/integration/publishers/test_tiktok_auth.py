# ruff: noqa: S105, S106  (valores inventados "test-…"; os nomes de campo contêm "token")
"""OAuth do TikTok (F5-T04 passo 2) com `MockTransport`: troca, renovação com rotação, revogação."""

import json

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.tiktok.auth import (
    ClientCredentials,
    TikTokRevokedError,
    build_authorize_url,
    exchange_code,
    parse_client_payload,
    refresh,
)

CLIENT = ClientCredentials(client_key="test-key-0000", client_secret="test-secret-0000")
TOKEN_HOST = "open.tiktokapis.com"


def _transport(
    status: int, body: dict[str, object], seen: list[httpx.Request]
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == TOKEN_HOST
        seen.append(request)
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handler)


def test_authorize_url_asks_for_video_publish_with_pkce() -> None:
    url = build_authorize_url(
        client_key="test-key-0000",
        redirect_uri="https://example.invalid/oauth/tiktok",
        state="49213.nonce",
        code_challenge="challenge",
    )

    assert "scope=video.publish" in url
    assert "code_challenge_method=S256" in url
    assert "state=49213.nonce" in url
    assert url.startswith("https://www.tiktok.com/")


async def test_exchange_sends_the_verifier_and_reads_the_tokens() -> None:
    seen: list[httpx.Request] = []
    body = {
        "access_token": "test-access-0000",
        "refresh_token": "test-refresh-0001",
        "open_id": "open-1",
        "expires_in": 7200,
        "refresh_expires_in": 15552000,
        "scope": "video.publish",
    }

    tokens = await exchange_code(
        client=CLIENT,
        code="auth-code",
        redirect_uri="https://example.invalid/oauth/tiktok",
        code_verifier="verifier-0000",
        transport=_transport(200, body, seen),
    )

    assert tokens.access_token == "test-access-0000"
    assert tokens.expires_in == 7200
    sent = dict(httpx.QueryParams(seen[0].content.decode()))
    assert sent["grant_type"] == "authorization_code"
    assert sent["code_verifier"] == "verifier-0000"


async def test_refresh_returns_a_new_refresh_token_that_replaces_the_old_one() -> None:
    seen: list[httpx.Request] = []
    body = {"access_token": "a", "refresh_token": "test-refresh-NEW", "expires_in": 7200}

    tokens = await refresh(
        client=CLIENT, refresh_token="test-refresh-OLD", transport=_transport(200, body, seen)
    )

    assert tokens.refresh_token == "test-refresh-NEW"
    assert dict(httpx.QueryParams(seen[0].content.decode()))["refresh_token"] == "test-refresh-OLD"


async def test_invalid_grant_means_the_account_was_revoked() -> None:
    with pytest.raises(TikTokRevokedError):
        await refresh(
            client=CLIENT,
            refresh_token="test-refresh-OLD",
            transport=_transport(400, {"error": "invalid_grant"}, []),
        )


async def test_server_error_is_retryable() -> None:
    with pytest.raises(RetryableError):
        await refresh(
            client=CLIENT,
            refresh_token="test-refresh-OLD",
            transport=_transport(503, {}, []),
        )


def test_client_payload_must_have_key_and_secret() -> None:
    parsed = parse_client_payload(json.dumps({"client_key": "k", "client_secret": "s"}))
    assert parsed == ClientCredentials("k", "s")
    with pytest.raises(PermanentError):
        parse_client_payload("{}")

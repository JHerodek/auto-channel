# ruff: noqa: S105, S106  (valores inventados "test-…"; os nomes de campo contêm "token")
"""Login e token da Meta para o Instagram (F5-T05 passo 2), com `MockTransport`."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest

from autochannel.publishers.instagram.auth import (
    AppCredentials,
    MetaRevokedError,
    build_authorize_url,
    exchange_long_lived,
    needs_renewal,
    renew_long_lived,
)

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
APP = AppCredentials(app_id="test-app-0000", app_secret="test-secret-0000")


def _transport(body: dict[str, object], status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host in {"graph.facebook.com", "graph.instagram.com"}, request.url
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handler)


@pytest.mark.parametrize(
    ("login_type", "host"),
    [
        ("facebook_login_for_business", "www.facebook.com"),
        ("business_login_for_instagram", "www.instagram.com"),
    ],
)
def test_each_login_type_has_its_own_authorize_endpoint(login_type: str, host: str) -> None:
    url = build_authorize_url(
        login_type, app_id="test-app-0000", redirect_uri="https://x.invalid/cb", state="1.n"
    )
    assert host in url
    assert "state=1.n" in url


def test_unknown_login_type_is_refused() -> None:
    from autochannel.jobs.errors import PermanentError

    with pytest.raises(PermanentError):
        build_authorize_url("outro", app_id="a", redirect_uri="https://x.invalid/cb", state="s")


async def test_long_lived_token_records_the_expiry() -> None:
    token = await exchange_long_lived(
        "business_login_for_instagram",
        app=APP,
        short_token="test-short-0000",
        now=NOW,
        transport=_transport({"access_token": "test-long-0000", "expires_in": 5184000}),
    )

    assert token.access_token == "test-long-0000"
    assert token.expires_at == NOW + timedelta(seconds=5184000)


async def test_renewal_uses_the_exchange_for_facebook_login() -> None:
    token = await renew_long_lived(
        "facebook_login_for_business",
        app=APP,
        token="test-long-0000",
        now=NOW,
        transport=_transport({"access_token": "test-long-0001", "expires_in": 5184000}),
    )

    assert token.access_token == "test-long-0001"


async def test_error_190_means_the_token_is_gone() -> None:
    with pytest.raises(MetaRevokedError):
        await exchange_long_lived(
            "business_login_for_instagram",
            app=APP,
            short_token="test-short-0000",
            now=NOW,
            transport=_transport({"error": {"code": 190, "message": "expired"}}, status=400),
        )


def test_a_token_close_to_expiry_needs_renewal() -> None:
    assert needs_renewal(NOW + timedelta(days=3), NOW) is True
    assert needs_renewal(NOW + timedelta(days=30), NOW) is False

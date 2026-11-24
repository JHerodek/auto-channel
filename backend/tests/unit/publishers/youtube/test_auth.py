import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from autochannel.providers.llm.errors import ProviderAuthError, RateLimitedError
from autochannel.publishers.youtube.auth import (
    REVENUE_SCOPE,
    REVENUE_SCOPES,
    SCOPES,
    build_authorize_url,
    exchange_code,
    fetch_own_channel,
    granted_scopes,
    new_pkce,
    parse_client_payload,
)


def test_pkce_challenge_is_s256_of_verifier() -> None:
    pair = new_pkce()
    assert 43 <= len(pair.verifier) <= 128
    expected = base64.urlsafe_b64encode(hashlib.sha256(pair.verifier.encode()).digest())
    assert pair.challenge == expected.rstrip(b"=").decode()


def test_authorize_url_has_the_required_parameters() -> None:
    url = build_authorize_url(
        client_id="cid", redirect_uri="http://127.0.0.1:8000/cb", state="st", code_challenge="ch"
    )
    query = parse_qs(urlparse(url).query)
    assert urlparse(url).netloc == "accounts.google.com"
    assert query["code_challenge_method"] == ["S256"]
    assert query["access_type"] == ["offline"]
    assert query["prompt"] == ["consent"]
    assert set(query["scope"][0].split(" ")) == set(SCOPES)
    assert len(SCOPES) == 3
    # Conexão inicial: sem o monetário e sem `include_granted_scopes` (autorização incremental).
    assert REVENUE_SCOPE not in query["scope"][0]
    assert "include_granted_scopes" not in query


def test_revenue_activation_asks_the_monetary_scope_incrementally() -> None:
    url = build_authorize_url(
        client_id="cid",
        redirect_uri="http://127.0.0.1:8000/cb",
        state="st",
        code_challenge="ch",
        scopes=REVENUE_SCOPES,
        include_granted_scopes=True,
    )
    query = parse_qs(urlparse(url).query)
    assert set(query["scope"][0].split(" ")) == set(REVENUE_SCOPES)
    assert REVENUE_SCOPE in REVENUE_SCOPES
    assert query["include_granted_scopes"] == ["true"]


def test_granted_scopes_keeps_known_scopes_and_falls_back_to_the_connection_set() -> None:
    returned = f"{SCOPES[0]} unknown-scope {REVENUE_SCOPE}"
    assert granted_scopes(returned) == (SCOPES[0], REVENUE_SCOPE)
    assert granted_scopes("") == SCOPES
    assert granted_scopes("x") == SCOPES


async def test_exchange_sends_verifier_and_returns_refresh_token() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"access_token": "a", "refresh_token": "r", "scope": "x"})

    tokens = await exchange_code(
        client_id="cid",
        client_secret=None,
        code="code-1",
        code_verifier="ver",
        redirect_uri="http://127.0.0.1:8000/cb",
        transport=httpx.MockTransport(handler),
    )
    assert tokens.refresh_token == "r"  # noqa: S105 (valor de teste)
    body = parse_qs(seen[0].content.decode())
    assert body["code_verifier"] == ["ver"]
    assert body["grant_type"] == ["authorization_code"]
    assert "client_secret" not in body


async def test_missing_refresh_token_is_an_error() -> None:
    transport = httpx.MockTransport(lambda _r: httpx.Response(200, json={"access_token": "a"}))
    with pytest.raises(ProviderAuthError):
        await exchange_code(
            client_id="c",
            client_secret=None,
            code="x",
            code_verifier="v",
            redirect_uri="http://127.0.0.1/cb",
            transport=transport,
        )


async def test_rate_limit_on_token_endpoint() -> None:
    transport = httpx.MockTransport(lambda _r: httpx.Response(429))
    with pytest.raises(RateLimitedError):
        await exchange_code(
            client_id="c",
            client_secret=None,
            code="x",
            code_verifier="v",
            redirect_uri="http://127.0.0.1/cb",
            transport=transport,
        )


async def test_channel_lookup_returns_id_and_title() -> None:
    body = {"items": [{"id": "UC123", "snippet": {"title": "Canal Sono"}}]}
    channel_id, title = await fetch_own_channel(
        "tok", transport=httpx.MockTransport(lambda _r: httpx.Response(200, json=body))
    )
    assert (channel_id, title) == ("UC123", "Canal Sono")


def test_client_payload_round_trip() -> None:
    from autochannel.publishers.youtube.auth import client_secret_payload

    assert parse_client_payload(client_secret_payload("cid", "sec")) == ("cid", "sec")
    assert parse_client_payload(client_secret_payload("cid", "")) == ("cid", None)

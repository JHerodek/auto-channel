"""Login e token de Página do Facebook (F5-T07 passo 2) com a Meta simulada. Sem rede real."""

from collections.abc import Mapping
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.publishers.facebook.auth import (
    PageAccessRevokedError,
    PageToken,
    build_authorize_url,
    choose_page,
    list_pages,
)

USER_TOKEN = "test-user-0000"  # noqa: S105 (valor inventado)


def _transport(body: Mapping[str, Any], status: int = 200) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "graph.facebook.com"
        assert request.url.path.endswith("/me/accounts")
        assert request.headers["Authorization"] == f"Bearer {USER_TOKEN}"
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handle)


def test_authorize_url_carries_state_and_redirect() -> None:
    url = build_authorize_url(
        app_id="app-1", redirect_uri="https://example.invalid/oauth/facebook", state="49213.n0"
    )
    query = parse_qs(urlparse(url).query)
    assert query["state"] == ["49213.n0"]
    assert query["redirect_uri"] == ["https://example.invalid/oauth/facebook"]
    assert "pages_manage_posts" in query["scope"][0]


async def test_lists_pages_with_their_own_tokens() -> None:
    body = {
        "data": [
            {"id": "p1", "name": "Canal A", "access_token": "test-page-a-0000"},
            {"id": "p2", "name": "Canal B", "access_token": "test-page-b-0000"},
        ]
    }
    pages = await list_pages(USER_TOKEN, transport=_transport(body))
    chosen = choose_page(pages, "p2")
    assert chosen.access_token == "test-page-b-0000"  # noqa: S105 (valor inventado)
    # o token é o da Página escolhida


def test_page_token_never_shows_in_repr() -> None:
    secret = "test-page-secret-0000"  # noqa: S105 (valor inventado)
    token = PageToken(page_id="p1", name="Canal", access_token=secret)
    assert secret not in repr(token)


def test_page_outside_the_list_is_refused() -> None:
    with pytest.raises(PermanentError) as info:
        choose_page([], "p9")
    assert info.value.code == "facebook.page_not_found"


async def test_revoked_token_raises_revoked_error() -> None:
    body = {"error": {"code": 190, "message": "expired"}}
    with pytest.raises(PageAccessRevokedError):
        await list_pages(USER_TOKEN, transport=_transport(body, status=400))

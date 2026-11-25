"""Escolha da Página do Facebook no app (F5-T33).

Sem rede: a Meta é um `httpx.MockTransport`; segredos inventados.
"""

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.credential import Credential
from autochannel.db.models.social_account import SocialAccount
from autochannel.publishers.facebook.auth import PageToken
from autochannel.publishers.meta.pending_pages import store_pending
from autochannel.secrets.service import CredentialService
from tests.integration.api.test_oauth_start import (
    APP_SECRET,
    CODE,
    KEK,
    LONG_TOKEN,
    RELAY,
    SHORT_TOKEN,
    _app,
    _begin,
    _meta_app,
    _project,
    _return,
    _reveal,
    _rows,
    _state_of,
)

TOKEN_1 = "test-page-token-one-0000"  # noqa: S105 (valor inventado)
TOKEN_2 = "test-page-token-two-0000"  # noqa: S105
SECRETS = (APP_SECRET, CODE, SHORT_TOKEN, LONG_TOKEN, TOKEN_1, TOKEN_2)
PENDING = "facebook_pending_pages"


@pytest.fixture
def client(full_client: TestClient) -> TestClient:
    _app(full_client).state.oauth_relay_url = RELAY
    return full_client


def _network(pages: list[dict[str, str]] | None = None) -> httpx.MockTransport:
    data = (
        [
            {"id": "p1", "name": "Página 1", "access_token": TOKEN_1},
            {"id": "p2", "name": "Página 2", "access_token": TOKEN_2},
        ]
        if pages is None
        else pages
    )

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/oauth/access_token"):
            token = LONG_TOKEN if "fb_exchange_token" in request.content.decode() else SHORT_TOKEN
            return httpx.Response(200, json={"access_token": token, "expires_in": 5184000})
        if request.url.path.endswith("/me/accounts"):
            return httpx.Response(200, json={"data": data})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def _connect(client: TestClient, tmp_path: Path, project_id: str, *, pages: Any = None) -> Any:
    _meta_app(tmp_path, project_id)
    state = _state_of(_begin(client, project_id, "facebook"))
    _app(client).state.oauth_transport = _network(pages)
    return _return(client, "facebook", state)


def _url(project_id: str, action: str) -> str:
    return f"/api/v1/projects/{project_id}/oauth/facebook/{action}"


def _no_leak(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text


def _pending_credentials(tmp_path: Path) -> list[Any]:
    return [c for c in _rows(tmp_path, Credential) if c.provider == PENDING]


def _store_pending_at(tmp_path: Path, project_id: str, now: datetime) -> None:
    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'full.db'}")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            await store_pending(
                CredentialService(session, KEK),
                uuid.UUID(project_id),
                [PageToken("p1", "Página 1", TOKEN_1)],
                now=now,
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def test_return_creates_no_account_and_keeps_the_pages_encrypted(
    client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(client)

    response = _connect(client, tmp_path, project_id)

    assert response.status_code == 200, response.text
    assert "Escolha a Página" in response.text
    _no_leak(response.text)
    assert _rows(tmp_path, SocialAccount) == []
    (pending,) = _pending_credentials(tmp_path)
    assert str(pending.scope_id) == project_id
    assert TOKEN_1.encode() not in pending.encrypted_payload  # só cifrado no cofre
    payload = json.loads(_reveal(tmp_path, pending.id))
    assert [p["page_id"] for p in payload["pages"]] == ["p1", "p2"]
    assert payload["expires_at"]  # a validade vai dentro do payload


def test_return_without_pages_is_an_error_and_leaves_no_pending(
    client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(client)

    response = _connect(client, tmp_path, project_id, pages=[])

    assert response.status_code == 400
    assert "Nenhuma Página" in response.text
    assert _pending_credentials(tmp_path) == []
    assert _rows(tmp_path, SocialAccount) == []


def test_pending_pages_lists_names_without_tokens(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _connect(client, tmp_path, project_id)

    response = client.get(_url(project_id, "pending-pages"))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["pages"] == [
        {"page_id": "p1", "name": "Página 1"},
        {"page_id": "p2", "name": "Página 2"},
    ]
    assert body["expires_at"]
    _no_leak(response.text)
    assert "access_token" not in response.text


def test_pending_pages_without_selection_is_409(client: TestClient) -> None:
    project_id = _project(client)
    response = client.get(_url(project_id, "pending-pages"))
    assert (response.status_code, response.json()["code"]) == (409, "oauth.no_pending_selection")


def test_select_page_connects_only_that_page_and_deletes_the_pending(
    client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(client)
    _connect(client, tmp_path, project_id)

    response = client.post(_url(project_id, "select-page"), json={"page_id": "p2"})

    assert response.status_code == 200, response.text
    _no_leak(response.text)
    (account,) = _rows(tmp_path, SocialAccount)
    assert (account.platform, account.external_account_id) == ("facebook", "p2")
    assert (account.status, str(account.project_id)) == ("connected", project_id)
    assert account.display_name == "Página 2"
    assert json.loads(_reveal(tmp_path, account.credential_id)) == {
        "access_token": TOKEN_2,
        "expires_at": None,
    }
    assert _pending_credentials(tmp_path) == []  # os tokens das outras Páginas sumiram
    for credential in _rows(tmp_path, Credential):
        assert TOKEN_1 not in _reveal(tmp_path, credential.id)
    audits = _rows(tmp_path, AuditLog)
    assert [a.action for a in audits if a.action == "social_account.connect"] == [
        "social_account.connect"
    ]
    _no_leak(json.dumps([a.after for a in audits] + [a.before for a in audits], default=str))
    again = client.get(_url(project_id, "pending-pages"))
    assert again.status_code == 409


def test_select_page_outside_the_list_is_422_and_keeps_the_pending(
    client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(client)
    _connect(client, tmp_path, project_id)

    response = client.post(_url(project_id, "select-page"), json={"page_id": "p9"})

    assert (response.status_code, response.json()["code"]) == (422, "oauth.page_not_pending")
    assert _rows(tmp_path, SocialAccount) == []
    assert len(_pending_credentials(tmp_path)) == 1


def test_select_page_without_pending_is_409(client: TestClient) -> None:
    project_id = _project(client)
    response = client.post(_url(project_id, "select-page"), json={"page_id": "p1"})
    assert (response.status_code, response.json()["code"]) == (409, "oauth.no_pending_selection")


def test_expired_pending_is_409_and_is_deleted(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _store_pending_at(tmp_path, project_id, datetime.now(UTC) - timedelta(minutes=11))

    listed = client.get(_url(project_id, "pending-pages"))

    assert (listed.status_code, listed.json()["code"]) == (409, "oauth.no_pending_selection")
    assert _pending_credentials(tmp_path) == []  # a expirada foi apagada (e o commit valeu)

    _store_pending_at(tmp_path, project_id, datetime.now(UTC) - timedelta(minutes=11))
    chosen = client.post(_url(project_id, "select-page"), json={"page_id": "p1"})
    assert chosen.status_code == 409
    assert _rows(tmp_path, SocialAccount) == []
    assert _pending_credentials(tmp_path) == []


def test_pending_is_isolated_by_project(client: TestClient, tmp_path: Path) -> None:
    """Segurança: um projeto nunca vê nem escolhe a pendência de outro."""
    mine = _project(client, "meu-canal")
    other = _project(client, "outro-canal")
    _connect(client, tmp_path, mine)

    seen = client.get(_url(other, "pending-pages"))
    chosen = client.post(_url(other, "select-page"), json={"page_id": "p1"})
    cancelled = client.post(_url(other, "cancel-selection"))

    assert seen.status_code == 409
    assert chosen.status_code == 409
    assert cancelled.status_code == 200
    assert _rows(tmp_path, SocialAccount) == []
    (pending,) = _pending_credentials(tmp_path)  # a do outro projeto segue intacta
    assert str(pending.scope_id) == mine
    assert client.get(_url(mine, "pending-pages")).status_code == 200


def test_a_new_connection_replaces_the_previous_pending(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _connect(client, tmp_path, project_id)
    _connect(
        client, tmp_path, project_id, pages=[{"id": "p3", "name": "Nova", "access_token": TOKEN_1}]
    )

    (pending,) = _pending_credentials(tmp_path)
    assert [p["page_id"] for p in json.loads(_reveal(tmp_path, pending.id))["pages"]] == ["p3"]


def test_cancel_deletes_the_pending_and_is_idempotent(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _connect(client, tmp_path, project_id)

    first = client.post(_url(project_id, "cancel-selection"))
    second = client.post(_url(project_id, "cancel-selection"))

    assert (first.status_code, second.status_code) == (200, 200)
    assert _pending_credentials(tmp_path) == []
    assert _rows(tmp_path, SocialAccount) == []


def test_selection_endpoints_need_the_instance_token(client: TestClient) -> None:
    project_id = _project(client)
    client.cookies.clear()
    assert client.get(_url(project_id, "pending-pages")).status_code == 401
    assert client.post(_url(project_id, "select-page"), json={"page_id": "p1"}).status_code == 401
    assert client.post(_url(project_id, "cancel-selection")).status_code == 401

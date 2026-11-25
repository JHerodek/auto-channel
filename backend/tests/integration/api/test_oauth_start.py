"""Início e retorno do OAuth de TikTok, Instagram e Facebook (F5-T27, ADR-013).

Sem rede: as redes são `httpx.MockTransport` em `app.state.oauth_transport`; segredos inventados.
"""

import asyncio
import json
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import Session

from autochannel.db.base import utcnow
from autochannel.db.engine import create_engine
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.credential import Credential
from autochannel.db.models.oauth_state import OAuthState
from autochannel.db.models.social_account import SocialAccount
from autochannel.secrets.kek import StaticKekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

KEK = StaticKekProvider(b"k" * 32)
RELAY = "https://relay.example.test/app"
CLIENT_SECRET = "test-client-secret-0000"  # noqa: S105 (valor inventado)
APP_SECRET = "test-app-secret-0000"  # noqa: S105
CODE = "test-code-0000"
REFRESH = "test-refresh-0000"
SHORT_TOKEN = "test-short-0000"  # noqa: S105
LONG_TOKEN = "test-long-0000"  # noqa: S105
PAGE_TOKEN = "test-page-0000"  # noqa: S105
IG_LOGIN = "business_login_for_instagram"
FB_LOGIN = "facebook_login_for_business"
SECRETS = (CLIENT_SECRET, APP_SECRET, CODE, REFRESH, SHORT_TOKEN, LONG_TOKEN, PAGE_TOKEN)


def _app(client: TestClient) -> Any:
    return client.app


def _project(client: TestClient, slug: str = "canal-sono") -> str:
    response = client.post("/api/v1/projects", json={"name": slug, "slug": slug})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _store(tmp_path: Path, project_id: str, provider: str, payload: dict[str, str]) -> None:
    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'full.db'}")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            await CredentialService(session, KEK).store(
                ScopeRef("project", uuid.UUID(project_id)),
                provider,
                "oauth_client",
                "App",
                json.dumps(payload),
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def _tiktok_app(tmp_path: Path, project_id: str) -> None:
    _store(
        tmp_path,
        project_id,
        "tiktok_app",
        {"client_key": "test-key", "client_secret": CLIENT_SECRET},
    )


def _meta_app(tmp_path: Path, project_id: str) -> None:
    _store(tmp_path, project_id, "meta_app", {"app_id": "1234", "app_secret": APP_SECRET})


def _rows(tmp_path: Path, model: Any) -> list[Any]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with Session(engine) as session:
        rows = list(session.scalars(select(model)))
        session.expunge_all()
    engine.dispose()
    return rows


def _reveal(tmp_path: Path, credential_id: uuid.UUID) -> str:
    async def run() -> str:
        engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'full.db'}")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            secret = await CredentialService(session, KEK).reveal(credential_id)
        await engine.dispose()
        return secret

    return asyncio.run(run())


def _begin(client: TestClient, project_id: str, platform: str, body: Any = None) -> Any:
    return client.post(f"/api/v1/projects/{project_id}/oauth/{platform}/start", json=body)


def _state_of(response: Any) -> str:
    return str(parse_qs(urlparse(response.json()["authorize_url"]).query)["state"][0])


def _return(client: TestClient, platform: str, state: str, code: str = CODE) -> Any:
    return client.get(f"/api/v1/oauth/{platform}/callback", params={"code": code, "state": state})


@pytest.fixture
def client(full_client: TestClient) -> TestClient:
    _app(full_client).state.oauth_relay_url = RELAY
    return full_client


def _no_leak(text: str) -> None:
    for secret in SECRETS:
        assert secret not in text


# ---------------------------------------------------------------- início


def test_tiktok_start_builds_url_state_and_pkce(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)

    response = _begin(client, project_id, "tiktok")

    assert response.status_code == 200, response.text
    assert response.json()["expires_in_s"] == 600
    url = urlparse(response.json()["authorize_url"])
    query = parse_qs(url.query)
    assert url.netloc == "www.tiktok.com"
    assert query["redirect_uri"] == [f"{RELAY}/oauth/tiktok/"]
    assert query["code_challenge_method"] == ["S256"]
    state = query["state"][0]
    port, _, nonce = state.partition(".")
    assert port == str(_app(client).state.oauth_port)
    assert len(nonce) >= 43  # 256 bits em base64 url-safe
    (row,) = _rows(tmp_path, OAuthState)
    assert (row.state, row.platform, str(row.project_id)) == (state, "tiktok", project_id)
    assert len(row.code_verifier) >= 43
    assert row.code_verifier not in response.text  # o verifier nunca sai do servidor
    assert (
        timedelta(minutes=9)
        < row.expires_at.replace(tzinfo=None) - utcnow().replace(tzinfo=None)
        <= timedelta(minutes=10)
    )
    _no_leak(response.text)


def test_each_start_has_a_fresh_state(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    first = _state_of(_begin(client, project_id, "tiktok"))
    second = _state_of(_begin(client, project_id, "tiktok"))
    assert first != second


def test_start_without_the_network_app_is_409(client: TestClient) -> None:
    project_id = _project(client)
    tiktok = _begin(client, project_id, "tiktok")
    facebook = _begin(client, project_id, "facebook")
    assert (tiktok.status_code, tiktok.json()["code"]) == (409, "tiktok.client_not_configured")
    assert (facebook.status_code, facebook.json()["code"]) == (409, "meta.app_not_configured")


@pytest.mark.parametrize("relay", ["", "http://relay.example.test", "javascript:alert(1)"])
def test_start_requires_an_https_relay(client: TestClient, tmp_path: Path, relay: str) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    _app(client).state.oauth_relay_url = relay

    response = _begin(client, project_id, "tiktok")

    assert response.status_code == 409
    assert response.json()["code"] == "oauth.relay_not_configured"
    assert _rows(tmp_path, OAuthState) == []  # nenhum pedido foi gasto


def test_redirect_uri_never_comes_from_user_input(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)

    response = _begin(client, project_id, "tiktok", {"redirect_uri": "https://evil.test/x"})

    query = parse_qs(urlparse(response.json()["authorize_url"]).query)
    assert query["redirect_uri"] == [f"{RELAY}/oauth/tiktok/"]


def test_instagram_start_needs_a_known_login_type(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _meta_app(tmp_path, project_id)
    for body in (None, {}, {"login_type": "outro"}):
        response = _begin(client, project_id, "instagram", body)
        assert response.status_code == 422
        assert response.json()["code"] == "instagram.login_type"
    assert _rows(tmp_path, OAuthState) == []


@pytest.mark.parametrize(
    ("login_type", "host"),
    [(FB_LOGIN, "www.facebook.com"), (IG_LOGIN, "www.instagram.com")],
)
def test_instagram_start_remembers_the_login_type(
    client: TestClient, tmp_path: Path, login_type: str, host: str
) -> None:
    project_id = _project(client)
    _meta_app(tmp_path, project_id)

    response = _begin(client, project_id, "instagram", {"login_type": login_type})

    assert response.status_code == 200, response.text
    url = urlparse(response.json()["authorize_url"])
    assert url.netloc == host
    assert parse_qs(url.query)["redirect_uri"] == [f"{RELAY}/oauth/instagram/"]
    (row,) = _rows(tmp_path, OAuthState)
    assert row.extra == {"login_type": login_type}
    _no_leak(response.text)


def test_facebook_start_uses_the_facebook_dialog(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _meta_app(tmp_path, project_id)

    response = _begin(client, project_id, "facebook")

    url = urlparse(response.json()["authorize_url"])
    assert url.netloc == "www.facebook.com"
    assert parse_qs(url.query)["redirect_uri"] == [f"{RELAY}/oauth/facebook/"]
    _no_leak(response.text)


def test_x_and_unknown_networks_do_not_start(client: TestClient) -> None:
    project_id = _project(client)
    assert _begin(client, project_id, "x").status_code == 409
    assert _begin(client, project_id, "x").json()["code"] == "oauth.platform_unavailable"
    assert _begin(client, project_id, "orkut").status_code == 404


def test_start_requires_the_instance_token(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    client.cookies.clear()
    assert _begin(client, project_id, "tiktok").status_code == 401


def test_start_is_scoped_to_an_existing_project(client: TestClient) -> None:
    assert _begin(client, str(uuid.uuid4()), "tiktok").status_code == 404


# ---------------------------------------------------------------- TikTok: retorno


def _tiktok_network(calls: list[httpx.Request], *, fail: bool = False) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if fail:
            return httpx.Response(400, json={"error": "invalid_request", "echo": CODE})
        return httpx.Response(
            200,
            json={
                "access_token": "test-access-0000",
                "refresh_token": REFRESH,
                "open_id": "open-1",
                "expires_in": 7200,
                "refresh_expires_in": 15552000,
                "scope": "video.publish",
            },
        )

    return httpx.MockTransport(handler)


def test_tiktok_full_flow_connects_the_account(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    state = _state_of(_begin(client, project_id, "tiktok"))
    (row,) = _rows(tmp_path, OAuthState)
    calls: list[httpx.Request] = []
    _app(client).state.oauth_transport = _tiktok_network(calls)

    response = _return(client, "tiktok", state)

    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    _no_leak(response.text)
    (call,) = calls
    form = parse_qs(call.content.decode())
    assert form["code"] == [CODE]
    assert form["code_verifier"] == [row.code_verifier]  # o PKCE do início volta na troca
    assert form["redirect_uri"] == [f"{RELAY}/oauth/tiktok/"]
    (account,) = _rows(tmp_path, SocialAccount)
    assert (account.platform, account.external_account_id) == ("tiktok", "open-1")
    assert (account.status, str(account.project_id)) == ("connected", project_id)
    assert account.credential_id is not None
    assert _reveal(tmp_path, account.credential_id) == REFRESH
    stored = [c for c in _rows(tmp_path, Credential) if c.provider == "tiktok"]
    assert REFRESH.encode() not in stored[0].encrypted_payload  # só cifrado no cofre
    audits = [a for a in _rows(tmp_path, AuditLog) if a.action == "social_account.connect"]
    assert len(audits) == 1
    assert REFRESH not in json.dumps(audits[0].after)


def test_tiktok_reconnect_reuses_the_account_and_replaces_the_secret(
    client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    _app(client).state.oauth_transport = _tiktok_network([])
    for _ in range(2):
        state = _state_of(_begin(client, project_id, "tiktok"))
        assert _return(client, "tiktok", state).status_code == 200

    (account,) = _rows(tmp_path, SocialAccount)
    assert len([c for c in _rows(tmp_path, Credential) if c.provider == "tiktok"]) == 1
    assert account.status == "connected"


def test_tiktok_exchange_failure_is_a_fixed_message_and_spends_the_state(
    client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    state = _state_of(_begin(client, project_id, "tiktok"))
    _app(client).state.oauth_transport = _tiktok_network([], fail=True)

    response = _return(client, "tiktok", state)

    assert response.status_code == 400
    assert "Inicie de novo" in response.text
    _no_leak(response.text)
    assert _rows(tmp_path, SocialAccount) == []
    again = _return(client, "tiktok", state)  # o pedido não se repete
    assert again.status_code == 400
    assert "já usada" in again.text


def test_state_from_another_network_cannot_be_spent(client: TestClient, tmp_path: Path) -> None:
    """Segurança: o `state` do TikTok não vale no retorno do Instagram nem do Facebook."""
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    _meta_app(tmp_path, project_id)
    state = _state_of(_begin(client, project_id, "tiktok"))
    calls: list[httpx.Request] = []
    _app(client).state.oauth_transport = _tiktok_network(calls)

    for platform in ("instagram", "facebook"):
        assert _return(client, platform, state).status_code == 400

    assert calls == []  # nenhuma troca foi tentada
    (row,) = _rows(tmp_path, OAuthState)
    assert row.used_at is None  # e o pedido do TikTok segue válido
    assert _return(client, "tiktok", state).status_code == 200


def test_state_from_another_port_is_refused(client: TestClient, tmp_path: Path) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    state = _state_of(_begin(client, project_id, "tiktok"))
    _, _, nonce = state.partition(".")
    assert _return(client, "tiktok", f"50001.{nonce}").status_code == 400


# ---------------------------------------------------------------- Meta: retorno


def _meta_network(calls: list[httpx.Request], *, fail: bool = False) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        url = request.url
        if fail:
            return httpx.Response(400, json={"error": {"code": 100, "message": CODE}})
        if url.host == "api.instagram.com":
            return httpx.Response(
                200, json={"data": [{"access_token": SHORT_TOKEN, "user_id": 17841400}]}
            )
        if url.path.endswith("/oauth/access_token") and url.host == "graph.facebook.com":
            form = parse_qs(request.content.decode())
            token = LONG_TOKEN if "fb_exchange_token" in form else SHORT_TOKEN
            return httpx.Response(200, json={"access_token": token, "expires_in": 5184000})
        if url.host == "graph.instagram.com":
            return httpx.Response(200, json={"access_token": LONG_TOKEN, "expires_in": 5184000})
        if url.path.endswith("/me/accounts"):
            fields = url.params.get("fields", "")
            if "instagram_business_account" in fields:
                return httpx.Response(
                    200,
                    json={
                        "data": [
                            {
                                "id": "p1",
                                "instagram_business_account": {
                                    "id": "17841999",
                                    "username": "sono",
                                },
                            },
                            {"id": "p2"},
                        ]
                    },
                )
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"id": "p1", "name": "Página 1", "access_token": PAGE_TOKEN},
                        {"id": "p2", "name": "Página 2", "access_token": PAGE_TOKEN},
                    ]
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.mark.parametrize(
    ("login_type", "profile_id"), [(FB_LOGIN, "17841999"), (IG_LOGIN, "17841400")]
)
def test_instagram_full_flow(
    client: TestClient, tmp_path: Path, login_type: str, profile_id: str
) -> None:
    project_id = _project(client)
    _meta_app(tmp_path, project_id)
    state = _state_of(_begin(client, project_id, "instagram", {"login_type": login_type}))
    calls: list[httpx.Request] = []
    _app(client).state.oauth_transport = _meta_network(calls)

    response = _return(client, "instagram", state)

    assert response.status_code == 200, response.text
    _no_leak(response.text)
    (account,) = _rows(tmp_path, SocialAccount)
    assert (account.platform, account.external_account_id) == ("instagram", profile_id)
    assert account.extra == {"login_type": login_type}
    assert account.credential_id is not None
    payload = json.loads(_reveal(tmp_path, account.credential_id))
    assert payload["access_token"] == LONG_TOKEN
    assert payload["expires_at"] is not None  # token de longa duração vence
    first = parse_qs(calls[0].content.decode())
    assert first["code"] == [CODE]
    assert first["redirect_uri"] == [f"{RELAY}/oauth/instagram/"]
    assert "code_verifier" not in first  # Meta sem PKCE (ADR-013)


def test_facebook_full_flow_waits_for_the_page_choice_then_connects_one_page(
    client: TestClient, tmp_path: Path
) -> None:
    """O retorno não conecta Páginas (F5-T33): guarda a lista e o app escolhe UMA."""
    project_id = _project(client)
    _meta_app(tmp_path, project_id)
    state = _state_of(_begin(client, project_id, "facebook"))
    _app(client).state.oauth_transport = _meta_network([])

    response = _return(client, "facebook", state)

    assert response.status_code == 200, response.text
    assert "Escolha a Página" in response.text
    _no_leak(response.text)
    assert _rows(tmp_path, SocialAccount) == []

    chosen = client.post(
        f"/api/v1/projects/{project_id}/oauth/facebook/select-page", json={"page_id": "p1"}
    )

    assert chosen.status_code == 200, chosen.text
    (account,) = _rows(tmp_path, SocialAccount)
    assert (account.platform, account.external_account_id) == ("facebook", "p1")
    assert account.status == "connected"
    payload = json.loads(_reveal(tmp_path, account.credential_id))
    assert payload == {"access_token": PAGE_TOKEN, "expires_at": None}


@pytest.mark.parametrize("platform", ["instagram", "facebook"])
def test_meta_exchange_failure_is_a_fixed_message(
    client: TestClient, tmp_path: Path, platform: str
) -> None:
    project_id = _project(client)
    _meta_app(tmp_path, project_id)
    body = {"login_type": FB_LOGIN} if platform == "instagram" else None
    state = _state_of(_begin(client, project_id, platform, body))
    _app(client).state.oauth_transport = _meta_network([], fail=True)

    response = _return(client, platform, state)

    assert response.status_code == 400
    _no_leak(response.text)
    assert _rows(tmp_path, SocialAccount) == []


def test_instagram_return_without_login_type_is_refused(client: TestClient, tmp_path: Path) -> None:
    """Pedido do Instagram sem `login_type` (ex.: criado por outro caminho) não conecta."""
    project_id = _project(client)
    _meta_app(tmp_path, project_id)
    state = _state_of(_begin(client, project_id, "instagram", {"login_type": FB_LOGIN}))
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with Session(engine) as session:
        row = session.get(OAuthState, state)
        assert row is not None
        row.extra = {}
        session.commit()
    engine.dispose()
    calls: list[httpx.Request] = []
    _app(client).state.oauth_transport = _meta_network(calls)

    assert _return(client, "instagram", state).status_code == 400
    assert calls == []


# ---------------------------------------------------------------- desconexão


def test_disconnect_removes_the_secret_and_marks_the_account(
    client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(client)
    _tiktok_app(tmp_path, project_id)
    _app(client).state.oauth_transport = _tiktok_network([])
    assert (
        _return(client, "tiktok", _state_of(_begin(client, project_id, "tiktok"))).status_code
        == 200
    )

    response = client.post(f"/api/v1/projects/{project_id}/oauth/tiktok/actions/disconnect")

    assert response.status_code == 200, response.text
    assert response.json() == {"status": "disconnected", "disconnected_accounts": 1}
    (account,) = _rows(tmp_path, SocialAccount)
    assert (account.status, account.credential_id) == ("disconnected", None)
    assert [c for c in _rows(tmp_path, Credential) if c.provider == "tiktok"] == []
    again = client.post(f"/api/v1/projects/{project_id}/oauth/tiktok/actions/disconnect")
    assert again.status_code == 409
    assert again.json()["code"] == "oauth.not_connected"


def test_disconnect_only_touches_the_project_in_the_path(
    client: TestClient, tmp_path: Path
) -> None:
    mine = _project(client, "meu-canal")
    other = _project(client, "outro-canal")
    for project_id in (mine, other):
        _tiktok_app(tmp_path, project_id)
    _app(client).state.oauth_transport = _tiktok_network([])
    for project_id in (mine, other):
        assert (
            _return(client, "tiktok", _state_of(_begin(client, project_id, "tiktok"))).status_code
            == 200
        )

    client.post(f"/api/v1/projects/{mine}/oauth/tiktok/actions/disconnect")

    by_project = {str(a.project_id): a.status for a in _rows(tmp_path, SocialAccount)}
    assert by_project == {mine: "disconnected", other: "connected"}

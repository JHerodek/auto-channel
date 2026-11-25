import asyncio
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.social_account import SocialAccount
from autochannel.publishers.youtube.auth import (
    REVENUE_SCOPE,
    REVENUE_SCOPES,
    client_secret_payload,
)
from autochannel.secrets.kek import StaticKekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

KEK = StaticKekProvider(b"k" * 32)
REFRESH_TOKEN = "rt-0000"  # noqa: S105 (valor de teste)
CLIENT_SECRET = "sec-0000"  # noqa: S105 (valor de teste)


def _fake_google(request: httpx.Request) -> httpx.Response:
    if request.url.host == "oauth2.googleapis.com":
        return httpx.Response(
            200, json={"access_token": "at", "refresh_token": REFRESH_TOKEN, "scope": "x"}
        )
    if request.url.host == "www.googleapis.com":
        return httpx.Response(
            200, json={"items": [{"id": "UCabc", "snippet": {"title": "Canal Sono"}}]}
        )
    return httpx.Response(404)


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono", "slug": "canal-sono"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _store_client(tmp_path: Path, project_id: str) -> None:
    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'full.db'}")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            await CredentialService(session, KEK).store(
                ScopeRef("project", uuid.UUID(project_id)),
                "google_oauth_client",
                "oauth_client",
                "Cliente Desktop",
                client_secret_payload("cid.apps", CLIENT_SECRET),
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def _accounts(tmp_path: Path) -> int:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with sessionmaker(engine)() as session:
        total = session.scalar(select(func.count()).select_from(SocialAccount))
    engine.dispose()
    return int(total or 0)


def _state_from(authorize_url: str) -> str:
    return parse_qs(urlparse(authorize_url).query)["state"][0]


def _set_fake_google(client: TestClient) -> None:
    app: Any = client.app
    app.state.oauth_transport = httpx.MockTransport(_fake_google)


def test_start_without_client_is_409(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    response = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start")
    assert response.status_code == 409
    assert response.json()["code"] == "oauth.client_not_configured"


def test_full_flow_connects_the_channel(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)

    started = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start")
    assert started.status_code == 200, started.text
    url = started.json()["authorize_url"]
    assert "code_challenge_method=S256" in url
    state = _state_from(url)

    # O retorno chega ao navegador do sistema: sem o cookie do token da instância.
    full_client.cookies.clear()
    callback = full_client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "auth-code", "state": state}
    )
    assert callback.status_code == 200, callback.text
    assert "Conta conectada" in callback.text
    assert "Canal Sono" in callback.text
    assert _accounts(tmp_path) == 1


def test_state_is_single_use(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    url = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start").json()[
        "authorize_url"
    ]
    state = _state_from(url)
    full_client.cookies.clear()
    first = full_client.get("/api/v1/oauth/youtube/callback", params={"code": "c", "state": state})
    assert first.status_code == 200
    second = full_client.get("/api/v1/oauth/youtube/callback", params={"code": "c", "state": state})
    assert second.status_code == 400
    assert "já usada" in second.text
    assert _accounts(tmp_path) == 1


def test_unknown_state_is_rejected(full_client: TestClient, tmp_path: Path) -> None:
    full_client.cookies.clear()
    response = full_client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "c", "state": "nao-existe"}
    )
    assert response.status_code == 400
    assert _accounts(tmp_path) == 0


def test_only_the_callback_is_exempt_from_the_token(full_client: TestClient) -> None:
    full_client.cookies.clear()
    protected = full_client.get("/api/v1/projects")
    assert protected.status_code == 401
    assert protected.json()["code"] == "security.missing_token"


def test_user_denial_stores_nothing(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    url = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start").json()[
        "authorize_url"
    ]
    full_client.cookies.clear()
    response = full_client.get(
        "/api/v1/oauth/youtube/callback",
        params={"error": "access_denied", "state": _state_from(url)},
    )
    assert response.status_code == 400
    assert _accounts(tmp_path) == 0


def test_expired_state_is_rejected(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    url = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start").json()[
        "authorize_url"
    ]
    state = _state_from(url)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    from datetime import UTC, datetime, timedelta

    from autochannel.db.models.oauth_state import OAuthState

    with sessionmaker(engine)() as session, session.begin():
        row = session.get(OAuthState, state)
        assert row is not None
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    engine.dispose()
    full_client.cookies.clear()
    response = full_client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "c", "state": state}
    )
    assert response.status_code == 400
    assert "expirada" in response.text
    assert _accounts(tmp_path) == 0


def test_secrets_do_not_leave_in_the_callback_page(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    url = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start").json()[
        "authorize_url"
    ]
    full_client.cookies.clear()
    page = full_client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "c", "state": _state_from(url)}
    ).text
    assert REFRESH_TOKEN not in page
    assert CLIENT_SECRET not in page


def test_real_browser_return_from_google_is_accepted(
    full_client: TestClient, tmp_path: Path
) -> None:
    """O redirect do Google chega com Sec-Fetch-Site cross-site; o callback precisa aceitar isso."""
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    url = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start").json()[
        "authorize_url"
    ]
    full_client.cookies.clear()
    response = full_client.get(
        "/api/v1/oauth/youtube/callback",
        params={"code": "c", "state": _state_from(url)},
        headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"},
    )
    assert response.status_code == 200, response.text
    assert _accounts(tmp_path) == 1


def test_cross_site_is_still_refused_everywhere_else(full_client: TestClient) -> None:
    response = full_client.get(
        "/api/v1/projects",
        headers={"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "navigate"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"


def test_cross_site_callback_with_origin_is_refused(full_client: TestClient) -> None:
    full_client.cookies.clear()
    response = full_client.get(
        "/api/v1/oauth/youtube/callback",
        params={"code": "c", "state": "x"},
        headers={
            "Sec-Fetch-Site": "cross-site",
            "Sec-Fetch-Mode": "navigate",
            "Origin": "https://evil.example",
        },
    )
    assert response.status_code == 403


def test_exempt_set_is_exactly_the_expected_one() -> None:
    from autochannel.api.auth.guard import EXEMPT_PATHS
    from autochannel.api.security import TOKEN_EXEMPT_PATHS

    # O callback do Lambda (F6-T03b) é isento só do token e do login: autentica pelo HMAC.
    assert {
        "/healthz",
        "/api/v1/session/bootstrap",
        "/api/v1/oauth/youtube/callback",
        "/api/v1/render/callback",
    } == TOKEN_EXEMPT_PATHS
    assert "/api/v1/oauth/youtube/callback" in EXEMPT_PATHS
    assert "/api/v1/render/callback" in EXEMPT_PATHS


class _FakeRevoker:
    def __init__(self, error: Exception | None = None) -> None:
        self.tokens: list[str] = []
        self._error = error

    async def revoke(self, token: str) -> bool:
        self.tokens.append(token)
        if self._error is not None:
            raise self._error
        return True


def _connect(client: TestClient, project_id: str) -> None:
    url = client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start").json()["authorize_url"]
    saved = dict(client.cookies)
    client.cookies.clear()  # o retorno do Google chega sem o cookie da instância
    callback = client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "c", "state": _state_from(url)}
    )
    assert callback.status_code == 200, callback.text
    for name, value in saved.items():
        client.cookies.set(name, value)


def test_reconnect_revokes_the_previous_token_at_google(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    revoker = _FakeRevoker()
    app: Any = full_client.app
    app.state.token_revoker = revoker
    _connect(full_client, project_id)
    assert revoker.tokens == []  # primeira conexão: nada a revogar
    _connect(full_client, project_id)
    assert revoker.tokens == [REFRESH_TOKEN]
    assert _accounts(tmp_path) == 1


def test_revoke_network_failure_does_not_block_reconnect(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    revoker = _FakeRevoker(error=httpx.ConnectError("sem rede"))
    app: Any = full_client.app
    app.state.token_revoker = revoker
    _connect(full_client, project_id)
    _connect(full_client, project_id)  # falha ao revogar, mas reconecta
    assert len(revoker.tokens) == 1
    assert _accounts(tmp_path) == 1


def _account_rows(tmp_path: Path) -> list[SocialAccount]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with sessionmaker(engine, expire_on_commit=False)() as session:
        rows = list(session.scalars(select(SocialAccount)))
    engine.dispose()
    return rows


def _count(tmp_path: Path, model: Any) -> int:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with sessionmaker(engine)() as session:
        total = session.scalar(select(func.count()).select_from(model))
    engine.dispose()
    return int(total or 0)


def _connected(full_client: TestClient, tmp_path: Path, revoker: _FakeRevoker) -> str:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    app: Any = full_client.app
    app.state.token_revoker = revoker
    _connect(full_client, project_id)
    return project_id


def test_disconnect_revokes_at_google_clears_the_vault_and_audits(
    full_client: TestClient, tmp_path: Path
) -> None:
    from autochannel.db.models.audit_log import AuditLog
    from autochannel.db.models.credential import Credential

    revoker = _FakeRevoker()
    project_id = _connected(full_client, tmp_path, revoker)
    before = _count(tmp_path, Credential)

    response = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/actions/disconnect")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "status": "disconnected",
        "disconnected_accounts": 1,
        "remote_revoked": True,
    }
    assert REFRESH_TOKEN not in response.text
    assert revoker.tokens == [REFRESH_TOKEN]
    (account,) = _account_rows(tmp_path)
    assert account.status == "disconnected"
    assert account.credential_id is None
    assert _count(tmp_path, Credential) == before - 1
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with sessionmaker(engine)() as session:
        actions = list(session.scalars(select(AuditLog.action)))
        dump = " ".join(str(row.after) for row in session.scalars(select(AuditLog)))
    engine.dispose()
    assert "social_account.disconnect" in actions
    assert REFRESH_TOKEN not in dump
    status = full_client.get(f"/api/v1/projects/{project_id}/publishing-status")
    assert status.json()["youtube"]["connected"] is False


def test_disconnect_with_revoke_failure_still_disconnects(
    full_client: TestClient, tmp_path: Path
) -> None:
    revoker = _FakeRevoker(error=httpx.ConnectError("sem rede"))
    project_id = _connected(full_client, tmp_path, revoker)

    response = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/actions/disconnect")

    assert response.status_code == 200, response.text
    assert response.json()["remote_revoked"] is False
    assert len(revoker.tokens) == 1
    (account,) = _account_rows(tmp_path)
    assert account.status == "disconnected"
    assert account.credential_id is None


def test_disconnect_without_account_is_409(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    response = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/actions/disconnect")
    assert response.status_code == 409
    assert response.json()["code"] == "oauth.not_connected"


def test_disconnect_in_another_project_is_404_and_keeps_the_account(
    full_client: TestClient, tmp_path: Path
) -> None:
    revoker = _FakeRevoker()
    _connected(full_client, tmp_path, revoker)
    response = full_client.post(f"/api/v1/projects/{uuid.uuid4()}/oauth/youtube/actions/disconnect")
    assert response.status_code == 404
    other = full_client.post("/api/v1/projects", json={"name": "Outro", "slug": "outro"}).json()
    isolated = full_client.post(f"/api/v1/projects/{other['id']}/oauth/youtube/actions/disconnect")
    assert isolated.status_code == 409  # a conta é do outro projeto
    assert revoker.tokens == []
    assert _account_rows(tmp_path)[0].status == "connected"


def test_reconnect_after_disconnect_reactivates_the_same_account(
    full_client: TestClient, tmp_path: Path
) -> None:
    revoker = _FakeRevoker()
    project_id = _connected(full_client, tmp_path, revoker)
    full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/actions/disconnect")
    _connect(full_client, project_id)
    (account,) = _account_rows(tmp_path)
    assert account.status == "connected"
    assert account.credential_id is not None
    assert revoker.tokens == [REFRESH_TOKEN]  # só a revogação da desconexão


async def test_google_token_revoker_posts_token_in_form_body() -> None:
    from autochannel.publishers.youtube.auth import GoogleTokenRevoker, revoke_quietly

    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200 if b"good" in request.content else 400)

    revoker = GoogleTokenRevoker(transport=httpx.MockTransport(handler))
    assert await revoke_quietly(revoker, "good-token") is True
    assert await revoke_quietly(revoker, "bad-token") is False
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == "https://oauth2.googleapis.com/revoke"
    assert request.content == b"token=good-token"
    assert "token" not in request.url.query.decode()


def _google_granting(scope: str) -> Any:
    """Google simulado que devolve `scope` no campo de escopos da troca de código."""

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(
                200, json={"access_token": "at", "refresh_token": REFRESH_TOKEN, "scope": scope}
            )
        return _fake_google(request)

    return handler


def test_connection_asks_only_the_base_scopes(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    body = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start").json()
    query = parse_qs(urlparse(body["authorize_url"]).query)
    assert REVENUE_SCOPE not in query["scope"][0]
    assert "include_granted_scopes" not in query
    assert REVENUE_SCOPE not in body["scopes"]


def test_enable_revenue_asks_the_monetary_scope_incrementally(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    response = full_client.post(f"/api/v1/projects/{project_id}/revenue/actions/enable")
    assert response.status_code == 200, response.text
    query = parse_qs(urlparse(response.json()["authorize_url"]).query)
    assert set(query["scope"][0].split(" ")) == set(REVENUE_SCOPES)
    assert query["include_granted_scopes"] == ["true"]


def test_enable_revenue_callback_records_the_monetary_scope(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    app: Any = full_client.app
    app.state.oauth_transport = httpx.MockTransport(_google_granting(" ".join(REVENUE_SCOPES)))
    url = full_client.post(f"/api/v1/projects/{project_id}/revenue/actions/enable").json()[
        "authorize_url"
    ]
    full_client.cookies.clear()
    callback = full_client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "c", "state": _state_from(url)}
    )
    assert callback.status_code == 200, callback.text
    (account,) = _account_rows(tmp_path)
    assert REVENUE_SCOPE in account.scopes


def test_disconnect_audits_the_analytics_purge(full_client: TestClient, tmp_path: Path) -> None:
    from autochannel.db.models.audit_log import AuditLog

    revoker = _FakeRevoker()
    project_id = _connected(full_client, tmp_path, revoker)
    response = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/actions/disconnect")
    assert response.status_code == 200, response.text
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with sessionmaker(engine)() as session:
        actions = list(session.scalars(select(AuditLog.action)))
    engine.dispose()
    assert "youtube.analytics.purge" in actions


def test_state_that_expires_between_check_and_update_is_not_spent(
    full_client: TestClient, tmp_path: Path, monkeypatch: Any
) -> None:
    """O prazo vale no próprio UPDATE atômico, não só na checagem anterior."""
    from datetime import timedelta

    from autochannel.api.oauth import youtube as module
    from autochannel.db.base import utcnow
    from autochannel.db.models.oauth_state import OAuthState

    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    _set_fake_google(full_client)
    url = full_client.post(f"/api/v1/projects/{project_id}/oauth/youtube/start").json()[
        "authorize_url"
    ]
    state = _state_from(url)
    real = utcnow
    calls = {"n": 0}

    def fake_now() -> Any:
        calls["n"] += 1
        # 1a chamada (checagem): agora; depois: o prazo de 10 min já passou.
        return real() if calls["n"] == 1 else real() + timedelta(hours=1)

    monkeypatch.setattr(module, "utcnow", fake_now)
    full_client.cookies.clear()
    response = full_client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "c", "state": state}
    )

    assert response.status_code == 400
    assert response.headers["cache-control"] == "no-store"
    assert _accounts(tmp_path) == 0
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with sessionmaker(engine)() as session:
        row = session.get(OAuthState, state)
        assert row is not None
        assert row.used_at is None
    engine.dispose()


def test_return_pages_are_never_cached(full_client: TestClient) -> None:
    full_client.cookies.clear()
    response = full_client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "c", "state": "nao-existe"}
    )
    assert response.headers["cache-control"] == "no-store"

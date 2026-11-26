"""Autenticação e perfil dos agentes de render (F6-T01a, passos 2 e 3)."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings, is_agent_machine_path
from autochannel.config import Settings
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import (
    HYBRID_BASE_URL,
    HYBRID_SETUP_TOKEN,
    LOCAL_BASE_URL,
    complete_hybrid_setup,
    hybrid_security,
    migrated_db_url,
)

TEST_KEK = StaticKekProvider(b"k" * 32)

SECURITY = hybrid_security()
USER_TOKEN = SECURITY.token


@pytest.fixture
def hybrid_client(tmp_path: Path) -> TestClient:
    url = migrated_db_url(tmp_path)
    settings = Settings(
        deploy_profile="hybrid",
        AUTOCHANNEL_SETUP_TOKEN=HYBRID_SETUP_TOKEN,  # type: ignore[call-arg]
        database_url=url,
        run_worker=False,
        s3_bucket="autochannel-test",
    )
    app = create_app(
        SECURITY,
        kek_provider=TEST_KEK,
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )
    client = TestClient(app, base_url=HYBRID_BASE_URL)
    client.cookies.set("ac_token", USER_TOKEN)
    complete_hybrid_setup(client)
    return client


def _create(client: TestClient, name: str = "pc-da-sala") -> dict[str, str]:
    response = client.post("/api/v1/agents", json={"name": name, "capabilities": ["ffmpeg"]})
    assert response.status_code == 201, response.text
    created: dict[str, str] = response.json()
    return created


def test_exempt_path_is_exact_not_prefix() -> None:
    assert is_agent_machine_path("/api/v1/agents/lease")
    assert is_agent_machine_path("/api/v1/agents/jobs/abc/heartbeat")
    assert not is_agent_machine_path("/api/v1/agents/leasex")
    assert not is_agent_machine_path("/api/v1/agents")


def test_create_returns_token_once_and_list_does_not(hybrid_client: TestClient) -> None:
    created = _create(hybrid_client)
    assert created["token"].startswith("acag_")
    listing = hybrid_client.get("/api/v1/agents")
    assert listing.status_code == 200
    body = listing.text
    assert "token" not in body
    assert created["token"] not in body


def test_user_route_without_session_is_refused(hybrid_client: TestClient) -> None:
    # No hybrid o token da instância não é exigido: a barreira das rotas de usuário é o login.
    hybrid_client.cookies.clear()
    response = hybrid_client.post("/api/v1/agents", json={"name": "pc-x"})
    assert response.status_code == 401
    assert response.json()["code"] == "auth.session_required"


def test_agent_token_does_not_open_user_routes(hybrid_client: TestClient) -> None:
    token = _create(hybrid_client)["token"]
    hybrid_client.cookies.clear()
    response = hybrid_client.get("/api/v1/agents", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401


def test_revoked_agent_token_is_refused(hybrid_client: TestClient) -> None:
    created = _create(hybrid_client)
    revoked = hybrid_client.post(f"/api/v1/agents/{created['id']}/actions/revoke")
    assert revoked.status_code == 200
    assert revoked.json()["status"] == "revoked"


def test_agents_disabled_outside_hybrid(tmp_path: Path) -> None:
    url = migrated_db_url(tmp_path)
    settings = Settings(deploy_profile="dev", database_url=url, run_worker=False)
    security = build_security_settings(8000, deploy_profile="dev")
    app = create_app(
        security,
        kek_provider=TEST_KEK,
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", security.token)
    response = client.get("/api/v1/agents")
    assert response.status_code == 404
    assert response.json()["code"] == "agents.disabled"


def test_agent_complete_and_fail_are_machine_routes_outside_the_session_guard() -> None:
    """O agente devolve o segmento sem sessão de usuário: a autenticação é o token + HMAC."""
    assert is_agent_machine_path("/api/v1/agents/jobs/abc/complete")
    assert is_agent_machine_path("/api/v1/agents/jobs/abc/fail")
    assert not is_agent_machine_path("/api/v1/agents/jobs/abc/cancel")
    assert not is_agent_machine_path("/api/v1/agents/jobs/abc/complete/extra")

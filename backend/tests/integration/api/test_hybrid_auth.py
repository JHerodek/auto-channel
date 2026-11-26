"""Perfil hybrid (F6-T05): login obrigatório, setup de uso único e cookie Secure."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import Settings
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import HYBRID_BASE_URL, HYBRID_PUBLIC_HOST, migrated_db_url

SETUP_TOKEN = "setup-token-0000"  # noqa: S105 - segredo de teste inventado
PASSWORD = "senha-de-teste-123"  # noqa: S105 - senha de teste inventada


@pytest.fixture
def hybrid(tmp_path: Path) -> Iterator[TestClient]:
    url = migrated_db_url(tmp_path, "hybrid-auth.db")
    security = build_security_settings(
        8000, deploy_profile="hybrid", public_host=HYBRID_PUBLIC_HOST
    )
    settings = Settings(  # type: ignore[call-arg]
        _env_file=None,
        deploy_profile="hybrid",
        database_url=url,
        s3_bucket="auto-channel-test",
        AUTOCHANNEL_SETUP_TOKEN=SETUP_TOKEN,
        storage_root=str(tmp_path / "storage"),
    )
    app = create_app(
        security,
        engine=create_engine(url),
        kek_provider=StaticKekProvider(b"k" * 32),
        run_worker=False,
        settings=settings,
    )
    # HTTPS: o cookie do perfil hybrid é Secure e o cliente só o envia em https.
    with TestClient(app, base_url=HYBRID_BASE_URL) as client:
        yield client


def test_without_session_user_routes_are_401_and_no_instance_token_needed(
    hybrid: TestClient,
) -> None:
    response = hybrid.get("/api/v1/projects")
    assert response.status_code == 401
    # Antes da configuração inicial, a guarda responde "setup_required" (ver guard.py).
    assert response.json()["code"] == "auth.setup_required"


def _logged_in(client: TestClient) -> TestClient:
    body = {"password": PASSWORD, "setup_token": SETUP_TOKEN}
    assert client.post("/api/v1/auth/setup", json=body).status_code == 200
    assert client.post("/api/v1/auth/login", json={"password": PASSWORD}).status_code == 204
    return client


def test_disable_is_refused_in_hybrid(hybrid: TestClient) -> None:
    _logged_in(hybrid)
    response = hybrid.post("/api/v1/auth/disable", json={"password": PASSWORD})
    assert response.status_code == 403
    assert response.json()["code"] == "auth.login_required_in_hybrid"


def test_enable_is_refused_in_hybrid(hybrid: TestClient) -> None:
    _logged_in(hybrid)
    response = hybrid.post("/api/v1/auth/enable", json={"password": PASSWORD})
    assert response.status_code == 409
    assert response.json()["code"] == "auth.login_required_in_hybrid"


def test_without_session_disable_is_401(hybrid: TestClient) -> None:
    response = hybrid.post("/api/v1/auth/disable", json={"password": PASSWORD})
    assert response.status_code == 401


def test_setup_with_wrong_token_is_401(hybrid: TestClient) -> None:
    response = hybrid.post(
        "/api/v1/auth/setup", json={"password": PASSWORD, "setup_token": "errado-0000"}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_setup_token"


def test_setup_is_single_use_and_then_login_works(hybrid: TestClient) -> None:
    body = {"password": PASSWORD, "setup_token": SETUP_TOKEN}
    assert hybrid.post("/api/v1/auth/setup", json=body).status_code == 200
    second = hybrid.post("/api/v1/auth/setup", json=body)
    assert second.status_code == 409
    assert second.json()["code"] == "auth.already_enabled"
    hybrid.cookies.clear()
    assert hybrid.get("/api/v1/projects").status_code == 401
    login = hybrid.post("/api/v1/auth/login", json={"password": PASSWORD})
    assert login.status_code == 204
    assert "Secure" in login.headers["set-cookie"]
    assert hybrid.get("/api/v1/projects").status_code == 200


def test_setup_rejects_short_password(hybrid: TestClient) -> None:
    response = hybrid.post(
        "/api/v1/auth/setup", json={"password": "curta", "setup_token": SETUP_TOKEN}
    )
    assert response.status_code == 422

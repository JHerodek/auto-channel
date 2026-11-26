import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.engine import create_engine
from tests.conftest import LOCAL_BASE_URL, migrated_db_url

PASSWORD = "senha-forte-123"  # noqa: S105  (senha de teste, inventada)


@pytest.fixture
def auth_client(
    tmp_path: Path, local_security: SecuritySettings
) -> Iterator[tuple[TestClient, Path]]:
    db_file = tmp_path / "login-api.db"
    app = create_app(
        local_security,
        engine=create_engine(migrated_db_url(tmp_path, "login-api.db")),
        run_worker=False,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        yield client, db_file


def _enable(client: TestClient) -> str:
    response = client.post("/api/v1/auth/enable", json={"password": PASSWORD})
    assert response.status_code == 200
    code: str = response.json()["recovery_code"]
    return code


def test_login_disabled_by_default_changes_nothing(auth_client: tuple[TestClient, Path]) -> None:
    client, _ = auth_client

    assert client.get("/api/v1/projects").status_code == 200
    status = client.get("/api/v1/auth/status").json()
    assert status == {"login_enabled": False, "authenticated": True}


def test_enabled_login_requires_session_and_status_is_public(
    auth_client: tuple[TestClient, Path],
) -> None:
    client, _ = auth_client
    _enable(client)
    client.cookies.delete("ac_session")

    assert client.get("/api/v1/projects").status_code == 401
    assert client.get("/api/v1/projects").json()["code"] == "auth.session_required"
    assert client.get("/api/v1/auth/status").json() == {
        "login_enabled": True,
        "authenticated": False,
    }

    assert client.post("/api/v1/auth/login", json={"password": PASSWORD}).status_code == 204
    assert client.get("/api/v1/projects").status_code == 200


def test_full_flow_enable_logout_wrong_login_right_login_disable(
    auth_client: tuple[TestClient, Path],
) -> None:
    client, _ = auth_client
    _enable(client)
    assert client.post("/api/v1/auth/logout").status_code == 204
    client.cookies.delete("ac_session")

    wrong = client.post("/api/v1/auth/login", json={"password": "errada-xxxx"})
    right = client.post("/api/v1/auth/login", json={"password": PASSWORD})
    disabled = client.post("/api/v1/auth/disable", json={"password": PASSWORD})

    assert wrong.status_code == 401
    assert right.status_code == 204
    assert disabled.status_code == 204
    assert client.get("/api/v1/projects").status_code == 200


def test_fourth_failure_returns_429_with_retry_after(
    auth_client: tuple[TestClient, Path],
) -> None:
    client, _ = auth_client
    _enable(client)
    client.cookies.delete("ac_session")

    for _ in range(4):
        client.post("/api/v1/auth/login", json={"password": "errada-xxxx"})
    blocked = client.post("/api/v1/auth/login", json={"password": PASSWORD})

    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) >= 1


def test_session_idle_longer_than_auto_lock_is_rejected(
    auth_client: tuple[TestClient, Path],
) -> None:
    client, db_file = auth_client
    _enable(client)
    client.cookies.delete("ac_session")
    assert client.post("/api/v1/auth/login", json={"password": PASSWORD}).status_code == 204
    assert client.get("/api/v1/projects").status_code == 200

    # Simula 31 minutos sem uso (auto_lock_minutes padrão = 30).
    stale = datetime.now(UTC) - timedelta(minutes=31)
    with sqlite3.connect(db_file) as conn:
        conn.execute("UPDATE sessions SET last_seen_at = ?", (stale.isoformat(sep=" "),))

    assert client.get("/api/v1/projects").status_code == 401


def test_logout_revokes_the_session(auth_client: tuple[TestClient, Path]) -> None:
    client, _ = auth_client
    _enable(client)
    token = client.cookies.get("ac_session")
    assert token is not None

    client.post("/api/v1/auth/logout")
    client.cookies.set("ac_session", token)

    assert client.get("/api/v1/projects").status_code == 401


def test_oauth_relay_callback_passes_the_session_guard_when_login_is_enabled(
    auth_client: tuple[TestClient, Path],
) -> None:
    # Retorno do OAuth chega do navegador do sistema, sem o cookie `ac_session` (SameSite=Strict).
    # Sem essa isenção, o login ligado derruba o fluxo do TikTok, Instagram, Facebook e X.
    client, _ = auth_client
    _enable(client)
    client.cookies.delete("ac_session")
    client.app.state.oauth_port = 49213  # type: ignore[attr-defined]
    response = client.get(
        "/api/v1/oauth/tiktok/callback", params={"code": "c-0000", "state": "49213.n-0000"}
    )
    # Chegou ao handler (sem 401): o fluxo do TikTok existe e o `state` inventado não.
    assert response.status_code == 400
    assert "não existe" in response.text

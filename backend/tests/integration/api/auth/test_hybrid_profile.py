"""Perfil `hybrid` (F6-T05, passo 1): login obrigatório, setup de uso único e Host fixo.

A matriz de perfil e rota fica aqui: no `hybrid` a API só atende o domínio público por
HTTPS, sem token da instância, e tudo que não é o setup exige sessão. Os valores de senha e de
token são inventados (ver tests/conftest.py).
"""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.config import Settings
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import (
    HYBRID_BASE_URL,
    HYBRID_PASSWORD,
    HYBRID_SETUP_TOKEN,
    LOCAL_BASE_URL,
    complete_hybrid_setup,
    hybrid_security,
    migrated_db_url,
)

NEW_PASSWORD = "nova-senha-do-painel-1"  # noqa: S105  (senha de teste, inventada)


def _hybrid_app(
    tmp_path: Path, *, setup_token: str = HYBRID_SETUP_TOKEN, base_url: str = HYBRID_BASE_URL
) -> TestClient:
    url = migrated_db_url(tmp_path, "hybrid.db")
    settings = Settings(
        deploy_profile="hybrid",
        database_url=url,
        run_worker=False,
        s3_bucket="autochannel-test",
        storage_root=(tmp_path / "storage").as_posix(),
        AUTOCHANNEL_SETUP_TOKEN=setup_token,  # type: ignore[call-arg]
    )
    app = create_app(
        hybrid_security(),
        kek_provider=StaticKekProvider(b"k" * 32),
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )
    return TestClient(app, base_url=base_url)


@pytest.fixture
def hybrid(tmp_path: Path) -> Iterator[TestClient]:
    client = _hybrid_app(tmp_path)
    with client:
        yield client


def test_nothing_is_served_before_the_setup(hybrid: TestClient) -> None:
    response = hybrid.get("/api/v1/projects")
    assert response.status_code == 401
    assert response.json()["code"] == "auth.setup_required"
    status = hybrid.get("/api/v1/auth/status").json()
    assert status == {"login_enabled": False, "authenticated": False}


def test_setup_with_wrong_token_is_401_and_changes_nothing(hybrid: TestClient) -> None:
    response = hybrid.post(
        "/api/v1/auth/setup", json={"setup_token": "token-errado-0000", "password": HYBRID_PASSWORD}
    )
    assert response.status_code == 401
    assert response.json()["code"] == "auth.invalid_setup_token"
    assert hybrid.get("/api/v1/auth/status").json()["login_enabled"] is False


def test_setup_with_short_password_is_422(hybrid: TestClient) -> None:
    response = hybrid.post(
        "/api/v1/auth/setup", json={"setup_token": HYBRID_SETUP_TOKEN, "password": "curta-123"}
    )
    assert response.status_code == 422
    assert response.json()["code"] == "auth.weak_password"
    assert hybrid.get("/api/v1/auth/status").json()["login_enabled"] is False


def test_setup_with_right_token_opens_session_and_gives_recovery_code_once(
    hybrid: TestClient,
) -> None:
    response = hybrid.post(
        "/api/v1/auth/setup",
        json={"setup_token": HYBRID_SETUP_TOKEN, "password": HYBRID_PASSWORD},
    )
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert HYBRID_PASSWORD not in response.text
    assert HYBRID_SETUP_TOKEN not in response.text
    cookie = response.headers["set-cookie"]
    assert "ac_session=" in cookie
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "samesite=strict" in cookie.lower()
    assert hybrid.get("/api/v1/projects").status_code == 200

    again = hybrid.post(
        "/api/v1/auth/setup",
        json={"setup_token": HYBRID_SETUP_TOKEN, "password": HYBRID_PASSWORD},
    )
    assert again.status_code == 409
    assert again.json()["code"] == "auth.already_enabled"


def test_setup_without_configured_token_is_503(tmp_path: Path) -> None:
    client = _hybrid_app(tmp_path, setup_token="")
    with client:
        response = client.post(
            "/api/v1/auth/setup",
            json={"setup_token": HYBRID_SETUP_TOKEN, "password": HYBRID_PASSWORD},
        )
    assert response.status_code == 503
    assert response.json()["code"] == "auth.setup_unavailable"


@pytest.fixture
def configured(hybrid: TestClient) -> tuple[TestClient, str]:
    code = complete_hybrid_setup(hybrid)
    return hybrid, code


def test_enable_and_disable_are_refused_in_hybrid(configured: tuple[TestClient, str]) -> None:
    client, _ = configured
    enable = client.post("/api/v1/auth/enable", json={"password": NEW_PASSWORD})
    assert enable.status_code == 409
    assert enable.json()["code"] == "auth.login_required_in_hybrid"

    disable = client.post("/api/v1/auth/disable", json={"password": HYBRID_PASSWORD})
    assert disable.status_code == 403
    assert disable.json()["code"] == "auth.login_required_in_hybrid"
    assert client.get("/api/v1/projects").status_code == 200  # o login continua valendo


def test_login_cookie_is_secure_and_wrong_password_is_401(
    configured: tuple[TestClient, str],
) -> None:
    client, _ = configured
    client.post("/api/v1/auth/logout")
    client.cookies.clear()
    wrong = client.post("/api/v1/auth/login", json={"password": "errada-0000000"})
    assert wrong.status_code == 401
    right = client.post("/api/v1/auth/login", json={"password": HYBRID_PASSWORD})
    assert right.status_code == 204
    assert "Secure" in right.headers["set-cookie"]
    assert client.get("/api/v1/projects").status_code == 200


def test_change_password_needs_the_hybrid_minimum(configured: tuple[TestClient, str]) -> None:
    client, _ = configured
    short = client.post(
        "/api/v1/auth/change-password",
        json={"old_password": HYBRID_PASSWORD, "new_password": "curta-123"},
    )
    assert short.status_code == 422
    ok = client.post(
        "/api/v1/auth/change-password",
        json={"old_password": HYBRID_PASSWORD, "new_password": NEW_PASSWORD},
    )
    assert ok.status_code == 204


def test_recover_changes_the_password_and_keeps_login_on(
    configured: tuple[TestClient, str],
) -> None:
    client, code = configured
    client.cookies.clear()
    wrong = client.post(
        "/api/v1/auth/recover",
        json={"code": "AAAAA-AAAAA-AAAAA-AAAAA", "new_password": NEW_PASSWORD},
    )
    assert wrong.status_code == 401

    missing = client.post("/api/v1/auth/recover", json={"code": code})
    assert missing.status_code == 422
    assert missing.json()["code"] == "auth.new_password_required"

    done = client.post("/api/v1/auth/recover", json={"code": code, "new_password": NEW_PASSWORD})
    assert done.status_code == 200
    new_code = done.json()["recovery_code"]
    assert new_code != code
    assert done.headers["cache-control"] == "no-store"

    assert client.post("/api/v1/auth/login", json={"password": HYBRID_PASSWORD}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"password": NEW_PASSWORD}).status_code == 204
    # O código antigo deixou de valer.
    reused = client.post("/api/v1/auth/recover", json={"code": code, "new_password": NEW_PASSWORD})
    assert reused.status_code == 401


def test_session_bootstrap_does_not_exist_in_hybrid(hybrid: TestClient) -> None:
    response = hybrid.post("/api/v1/session/bootstrap", json={"token": "qualquer"})
    assert response.status_code == 404


def test_host_outside_the_public_name_is_400(tmp_path: Path) -> None:
    client = _hybrid_app(tmp_path, base_url=LOCAL_BASE_URL)  # Host: 127.0.0.1:8000
    with client:
        response = client.get("/healthz")
    assert response.status_code == 400
    assert response.json()["code"] == "security.invalid_host"


def test_foreign_origin_is_403(configured: tuple[TestClient, str]) -> None:
    client, _ = configured
    response = client.post("/api/v1/auth/logout", headers={"Origin": "https://site-hostil.exemplo"})
    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"


def test_healthz_gives_no_proof_in_hybrid(hybrid: TestClient) -> None:
    response = hybrid.get("/healthz", params={"challenge": "desafio"})
    assert response.status_code == 200
    assert "proof" not in response.json()


def test_request_without_any_token_still_reaches_the_login_rule(
    configured: tuple[TestClient, str],
) -> None:
    """Sem token da instância, a barreira é a sessão: sem cookie a rota responde 401 de login."""
    client, _ = configured
    client.cookies.clear()
    response = client.get("/api/v1/projects")
    assert response.status_code == 401
    assert response.json()["code"] == "auth.session_required"


def test_desktop_profile_keeps_login_optional(tmp_path: Path) -> None:
    """Desktop e dev não mudam: sem setup, o login fica desligado e pode ser ligado (ADR-012)."""
    from autochannel.api.security import build_security_settings
    from tests.conftest import LOCAL_BASE_URL as LOCAL

    url = migrated_db_url(tmp_path, "desktop.db")
    security = build_security_settings(8000, deploy_profile="desktop")
    app = create_app(
        security,
        kek_provider=StaticKekProvider(b"k" * 32),
        engine=create_engine(url),
        run_worker=False,
        settings=Settings(deploy_profile="desktop", database_url=url, run_worker=False),
    )
    client = TestClient(app, base_url=LOCAL)
    client.cookies.set("ac_token", security.token)
    assert (
        client.post(
            "/api/v1/auth/setup", json={"setup_token": "x" * 40, "password": HYBRID_PASSWORD}
        ).status_code
        == 404
    )
    assert client.get("/api/v1/projects").status_code == 200
    assert client.get("/api/v1/auth/status").json() == {
        "login_enabled": False,
        "authenticated": True,
    }

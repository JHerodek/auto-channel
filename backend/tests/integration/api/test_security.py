from pathlib import Path

from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.engine import create_engine
from tests.conftest import LOCAL_BASE_URL, migrated_db_url


def _client(cfg: SecuritySettings, tmp_path: Path) -> TestClient:
    app = create_app(cfg, engine=create_engine(migrated_db_url(tmp_path)), run_worker=False)
    return TestClient(app, base_url=LOCAL_BASE_URL)


def test_bootstrap_with_right_token_sets_strict_httponly_cookie(
    local_security: SecuritySettings,
    tmp_path: Path,
) -> None:
    client = _client(local_security, tmp_path)

    response = client.post("/api/v1/session/bootstrap", json={"token": local_security.token})

    assert response.status_code == 204
    set_cookie = response.headers["set-cookie"].lower()
    assert "ac_token=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=strict" in set_cookie
    assert "path=/" in set_cookie


def test_bootstrap_with_wrong_token_is_refused(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    client = _client(local_security, tmp_path)

    response = client.post("/api/v1/session/bootstrap", json={"token": "errado"})

    assert response.status_code == 401
    assert response.json()["code"] == "security.invalid_token"
    assert "set-cookie" not in response.headers


def test_healthz_has_security_headers_and_no_cors(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    client = _client(local_security, tmp_path)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "access-control-allow-origin" not in response.headers


def _anonymous(cfg: SecuritySettings, tmp_path: Path) -> TestClient:
    client = _client(cfg, tmp_path)
    client.cookies.clear()
    return client


def test_forged_host_is_refused(local_security: SecuritySettings, tmp_path: Path) -> None:
    client = _anonymous(local_security, tmp_path)

    response = client.get("/healthz", headers={"Host": "evil.example"})

    assert response.status_code == 400
    assert response.json()["code"] == "security.invalid_host"


def test_dns_rebinding_host_is_refused(local_security: SecuritySettings, tmp_path: Path) -> None:
    client = _anonymous(local_security, tmp_path)

    response = client.get("/healthz", headers={"Host": "127.0.0.1.evil.example:8000"})

    assert response.status_code == 400
    assert response.json()["code"] == "security.invalid_host"


def test_request_without_token_is_refused(local_security: SecuritySettings, tmp_path: Path) -> None:
    client = _anonymous(local_security, tmp_path)

    response = client.get("/api/v1/system/version")

    assert response.status_code == 401
    assert response.json()["code"] == "security.missing_token"


def test_wrong_token_cookie_is_refused(local_security: SecuritySettings, tmp_path: Path) -> None:
    client = _anonymous(local_security, tmp_path)
    client.cookies.set("ac_token", "abc")

    response = client.get("/api/v1/system/version")

    assert response.status_code == 401
    assert response.json()["code"] == "security.invalid_token"


def test_right_token_cookie_is_accepted(local_security: SecuritySettings, tmp_path: Path) -> None:
    client = _anonymous(local_security, tmp_path)
    client.cookies.set("ac_token", local_security.token)

    response = client.get("/api/v1/system/version")

    assert response.status_code == 200


def test_bearer_token_is_accepted(local_security: SecuritySettings, tmp_path: Path) -> None:
    client = _anonymous(local_security, tmp_path)

    response = client.get(
        "/api/v1/system/version",
        headers={"Authorization": f"Bearer {local_security.token}"},
    )

    assert response.status_code == 200


def test_hostile_origin_on_mutating_request_is_refused(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    client = _anonymous(local_security, tmp_path)

    response = client.post(
        "/api/v1/session/bootstrap",
        json={"token": local_security.token},
        headers={"Origin": "https://evil.example"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"


def test_local_origin_on_mutating_request_passes_security(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    client = _anonymous(local_security, tmp_path)

    response = client.post(
        "/api/v1/session/bootstrap",
        json={"token": local_security.token},
        headers={"Origin": "http://127.0.0.1:8000"},
    )

    assert response.status_code == 204


def test_preflight_gets_no_cors_headers(local_security: SecuritySettings, tmp_path: Path) -> None:
    client = _anonymous(local_security, tmp_path)

    response = client.options(
        "/api/v1/system/version",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert not any(name.lower().startswith("access-control-") for name in response.headers)


def test_origin_is_checked_on_get_and_any_path(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    client = _anonymous(local_security, tmp_path)
    client.cookies.set("ac_token", local_security.token)

    response = client.get("/api/v1/system/version", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"


def test_cross_site_fetch_metadata_is_refused(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    client = _anonymous(local_security, tmp_path)
    client.cookies.set("ac_token", local_security.token)

    response = client.get("/api/v1/system/version", headers={"Sec-Fetch-Site": "cross-site"})

    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"


def test_a_stale_cookie_does_not_cancel_a_correct_bearer_token(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    client = _client(local_security, tmp_path)
    client.cookies.set("ac_token", "cookie-velho-invalido")

    response = client.get(
        "/api/v1/system/version",
        headers={"Authorization": f"Bearer {local_security.token}"},
    )

    assert response.status_code == 200


def test_wrong_cookie_and_wrong_bearer_is_still_refused(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    client = _client(local_security, tmp_path)
    client.cookies.set("ac_token", "cookie-velho-invalido")

    response = client.get(
        "/api/v1/system/version", headers={"Authorization": "Bearer tambem-invalido"}
    )

    assert response.status_code == 401

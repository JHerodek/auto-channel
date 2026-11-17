from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from tests.conftest import LOCAL_BASE_URL


def _client(cfg: SecuritySettings) -> TestClient:
    return TestClient(create_app(cfg), base_url=LOCAL_BASE_URL)


def test_bootstrap_with_right_token_sets_strict_httponly_cookie(
    local_security: SecuritySettings,
) -> None:
    client = _client(local_security)

    response = client.post("/api/v1/session/bootstrap", json={"token": local_security.token})

    assert response.status_code == 204
    set_cookie = response.headers["set-cookie"].lower()
    assert "ac_token=" in set_cookie
    assert "httponly" in set_cookie
    assert "samesite=strict" in set_cookie
    assert "path=/" in set_cookie


def test_bootstrap_with_wrong_token_is_refused(local_security: SecuritySettings) -> None:
    client = _client(local_security)

    response = client.post("/api/v1/session/bootstrap", json={"token": "errado"})

    assert response.status_code == 401
    assert response.json()["code"] == "security.invalid_token"
    assert "set-cookie" not in response.headers


def test_healthz_has_security_headers_and_no_cors(local_security: SecuritySettings) -> None:
    client = _client(local_security)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert response.headers["x-frame-options"] == "DENY"
    assert "default-src 'none'" in response.headers["content-security-policy"]
    assert "access-control-allow-origin" not in response.headers


def _anonymous(cfg: SecuritySettings) -> TestClient:
    client = _client(cfg)
    client.cookies.clear()
    return client


def test_forged_host_is_refused(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)

    response = client.get("/healthz", headers={"Host": "evil.example"})

    assert response.status_code == 400
    assert response.json()["code"] == "security.invalid_host"


def test_dns_rebinding_host_is_refused(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)

    response = client.get("/healthz", headers={"Host": "127.0.0.1.evil.example:8000"})

    assert response.status_code == 400
    assert response.json()["code"] == "security.invalid_host"


def test_request_without_token_is_refused(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)

    response = client.get("/api/v1/system/version")

    assert response.status_code == 401
    assert response.json()["code"] == "security.missing_token"


def test_wrong_token_cookie_is_refused(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)
    client.cookies.set("ac_token", "abc")

    response = client.get("/api/v1/system/version")

    assert response.status_code == 401
    assert response.json()["code"] == "security.invalid_token"


def test_right_token_cookie_is_accepted(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)
    client.cookies.set("ac_token", local_security.token)

    response = client.get("/api/v1/system/version")

    assert response.status_code == 200


def test_bearer_token_is_accepted(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)

    response = client.get(
        "/api/v1/system/version",
        headers={"Authorization": f"Bearer {local_security.token}"},
    )

    assert response.status_code == 200


def test_hostile_origin_on_mutating_request_is_refused(
    local_security: SecuritySettings,
) -> None:
    client = _anonymous(local_security)

    response = client.post(
        "/api/v1/session/bootstrap",
        json={"token": local_security.token},
        headers={"Origin": "https://evil.example"},
    )

    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"


def test_local_origin_on_mutating_request_passes_security(
    local_security: SecuritySettings,
) -> None:
    client = _anonymous(local_security)

    response = client.post(
        "/api/v1/session/bootstrap",
        json={"token": local_security.token},
        headers={"Origin": "http://127.0.0.1:8000"},
    )

    assert response.status_code == 204


def test_preflight_gets_no_cors_headers(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)

    response = client.options(
        "/api/v1/system/version",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert not any(name.lower().startswith("access-control-") for name in response.headers)


def test_hostile_origin_on_sse_is_refused(local_security: SecuritySettings) -> None:
    app = create_app(local_security)

    async def events() -> dict[str, str]:  # rota de teste até a F0-T16 (EventBus/SSE)
        return {"ok": "yes"}

    app.add_api_route("/api/v1/events", events, methods=["GET"])
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", local_security.token)

    response = client.get("/api/v1/events", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"


def test_origin_is_checked_on_get_and_any_path(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)
    client.cookies.set("ac_token", local_security.token)

    response = client.get("/api/v1/system/version", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"


def test_cross_site_fetch_metadata_is_refused(local_security: SecuritySettings) -> None:
    client = _anonymous(local_security)
    client.cookies.set("ac_token", local_security.token)

    response = client.get("/api/v1/system/version", headers={"Sec-Fetch-Site": "cross-site"})

    assert response.status_code == 403
    assert response.json()["code"] == "security.invalid_origin"

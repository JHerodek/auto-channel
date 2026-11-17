import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL, migrated_db_url


class _FakeShutdown:
    def __init__(self) -> None:
        self.calls = 0

    def request_shutdown(self) -> None:
        self.calls += 1


@pytest.fixture
def client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    app = create_app(
        local_security,
        engine=create_engine(migrated_db_url(tmp_path)),
        kek_provider=StaticKekProvider(b"k" * 32),
        run_worker=False,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as test_client:
        test_client.cookies.set("ac_token", local_security.token)
        yield test_client


def test_shutdown_requests_exactly_one_stop(client: TestClient) -> None:
    fake = _FakeShutdown()
    client.app.state.shutdown = fake  # type: ignore[attr-defined]

    response = client.post("/api/v1/system/shutdown")

    assert response.status_code == 202
    assert fake.calls == 1


def test_shutdown_without_token_is_still_refused(
    local_security: SecuritySettings, client: TestClient
) -> None:
    fake = _FakeShutdown()
    client.app.state.shutdown = fake  # type: ignore[attr-defined]
    client.cookies.clear()

    response = client.post("/api/v1/system/shutdown")

    assert response.status_code == 401
    assert fake.calls == 0


def test_gemini_credential_test_is_unsupported_until_f1(client: TestClient) -> None:
    created = client.post(
        "/api/v1/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "Principal", "secret": "k-0000"},
    )
    credential_id = created.json()["id"]

    response = client.post(f"/api/v1/credentials/{credential_id}/test")

    assert response.status_code == 200
    assert response.json() == {"status": "unsupported"}


def test_test_endpoint_hides_unknown_credentials(client: TestClient) -> None:
    response = client.post(f"/api/v1/credentials/{uuid.uuid4()}/test")

    assert response.status_code == 404


def test_me_accepts_auto_lock_minutes_within_range(client: TestClient) -> None:
    ok = client.patch("/api/v1/me", json={"auto_lock_minutes": 15})
    too_small = client.patch("/api/v1/me", json={"auto_lock_minutes": 1})

    assert ok.status_code == 200
    assert ok.json()["auto_lock_minutes"] == 15
    assert too_small.status_code == 422

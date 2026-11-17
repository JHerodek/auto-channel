from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.engine import create_engine
from tests.conftest import LOCAL_BASE_URL, migrated_db_url

PASSWORD = "CANARY-pass-1111"  # noqa: S105  (senha de teste, inventada)
NEW_PASSWORD = "CANARY-novo-2222"  # noqa: S105


@pytest.fixture
def client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    app = create_app(
        local_security, engine=create_engine(migrated_db_url(tmp_path)), run_worker=False
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as test_client:
        test_client.cookies.set("ac_token", local_security.token)
        yield test_client


def test_every_auth_action_is_audited_and_no_secret_reaches_the_log(client: TestClient) -> None:
    code = client.post("/api/v1/auth/enable", json={"password": PASSWORD}).json()["recovery_code"]
    client.post(
        "/api/v1/auth/change-password",
        json={"old_password": PASSWORD, "new_password": NEW_PASSWORD},
    )
    new_code = client.post("/api/v1/auth/recovery-code", json={"password": NEW_PASSWORD}).json()[
        "recovery_code"
    ]
    client.post("/api/v1/auth/disable", json={"password": NEW_PASSWORD})

    body = client.get("/api/v1/audit-logs", params={"limit": "200"})
    actions = [row["action"] for row in body.json()["items"]]

    assert actions == [
        "auth.enable",
        "auth.change_password",
        "auth.recovery_code_regenerated",
        "auth.disable",
    ]
    for secret in (PASSWORD, NEW_PASSWORD, code, new_code):
        assert secret not in body.text
    assert all(row["actor_id"] == "local" for row in body.json()["items"])


def test_recover_is_audited(client: TestClient) -> None:
    code = client.post("/api/v1/auth/enable", json={"password": PASSWORD}).json()["recovery_code"]
    client.cookies.delete("ac_session")

    client.post("/api/v1/auth/recover", json={"code": code})

    actions = [r["action"] for r in client.get("/api/v1/audit-logs").json()["items"]]
    assert "auth.recover" in actions


def test_profile_changes_are_audited(client: TestClient) -> None:
    client.patch("/api/v1/me", json={"theme": "dark", "auto_lock_minutes": 15})

    (row,) = client.get("/api/v1/audit-logs", params={"action": "me.patch"}).json()["items"]

    assert row["after"] == {"theme": "dark", "auto_lock_minutes": 15}
    assert row["before"]["theme"] == "system"

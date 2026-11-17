import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.engine import create_engine
from tests.conftest import LOCAL_BASE_URL, migrated_db_url

CANARY_PASSWORD = "CANARY-pass-9999"  # noqa: S105  (senha de teste, inventada)


@pytest.fixture
def client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    app = create_app(
        local_security,
        engine=create_engine(migrated_db_url(tmp_path)),
        run_worker=False,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as test_client:
        test_client.cookies.set("ac_token", local_security.token)
        yield test_client


def test_password_never_leaks_to_responses_logs_or_database(
    client: TestClient,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    responses = [
        client.post("/api/v1/auth/enable", json={"password": CANARY_PASSWORD}),
        client.post("/api/v1/auth/login", json={"password": "errada-xxxx"}),
        client.post("/api/v1/auth/logout"),
        client.get("/api/v1/auth/status"),
        client.post("/api/v1/auth/login", json={"password": CANARY_PASSWORD}),
        client.post(
            "/api/v1/auth/change-password",
            json={"old_password": CANARY_PASSWORD, "new_password": "nova-senha-88"},
        ),
    ]

    for response in responses:
        assert CANARY_PASSWORD not in response.text
    assert CANARY_PASSWORD not in caplog.text
    assert CANARY_PASSWORD not in capsys.readouterr().out

    raw_database = (tmp_path / "app.db").read_bytes()
    assert CANARY_PASSWORD.encode() not in raw_database


def test_recovery_code_is_returned_once_and_not_stored_in_plain_text(
    client: TestClient, tmp_path: Path
) -> None:
    enabled = client.post("/api/v1/auth/enable", json={"password": CANARY_PASSWORD})
    code: str = enabled.json()["recovery_code"]

    assert code.count("-") == 3
    assert code.encode() not in (tmp_path / "app.db").read_bytes()
    # Uma vez exibido, o código não volta em nenhuma leitura posterior.
    status = client.get("/api/v1/auth/status")
    assert code not in status.text

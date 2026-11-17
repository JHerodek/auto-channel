from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL, migrated_db_url


@pytest.fixture
def keyed_client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    """Cliente com KEK estática: sem ela o cofre não grava credenciais."""
    app = create_app(
        local_security,
        engine=create_engine(migrated_db_url(tmp_path)),
        kek_provider=StaticKekProvider(b"k" * 32),
        run_worker=False,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        yield client


def _onboarding(client: TestClient) -> dict[str, object]:
    body: dict[str, object] = client.get("/api/v1/system/onboarding").json()
    return body


def test_empty_database_is_not_onboarded(keyed_client: TestClient) -> None:
    assert _onboarding(keyed_client) == {
        "vault_ready": True,
        "has_gemini_key": False,
        "project_count": 0,
        "completed": False,
    }


def test_project_without_key_is_incomplete(keyed_client: TestClient) -> None:
    keyed_client.post("/api/v1/projects", json={"name": "Canal"})

    assert _onboarding(keyed_client) == {
        "vault_ready": True,
        "has_gemini_key": False,
        "project_count": 1,
        "completed": False,
    }


def test_key_without_project_is_incomplete(keyed_client: TestClient) -> None:
    keyed_client.post(
        "/api/v1/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "Principal", "secret": "k-0000"},
    )

    assert _onboarding(keyed_client) == {
        "vault_ready": True,
        "has_gemini_key": True,
        "project_count": 0,
        "completed": False,
    }


def test_key_and_project_complete_onboarding(keyed_client: TestClient) -> None:
    keyed_client.post(
        "/api/v1/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "Principal", "secret": "k-0000"},
    )
    keyed_client.post("/api/v1/projects", json={"name": "Canal"})

    assert _onboarding(keyed_client) == {
        "vault_ready": True,
        "has_gemini_key": True,
        "project_count": 1,
        "completed": True,
    }


def test_missing_master_key_is_reported_and_explained(api_client: TestClient) -> None:
    """Sem APP_MASTER_KEY o cofre não grava: a UI precisa saber disso e dizer o que fazer."""
    status = api_client.get("/api/v1/system/onboarding").json()
    saved = api_client.post(
        "/api/v1/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "Principal", "secret": "k-0000"},
    )

    assert status["vault_ready"] is False
    assert saved.status_code == 503
    assert "APP_MASTER_KEY" in saved.json()["title"]

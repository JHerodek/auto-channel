from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL

CANARY = "CANARY-secret-9999"


@pytest.fixture
def keyed_client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    """Cliente com KEK estática: necessário para gravar credenciais."""
    db_file = tmp_path / "audit-keyed.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    app = create_app(
        local_security,
        engine=create_engine(f"sqlite+aiosqlite:///{db_file}"),
        kek_provider=StaticKekProvider(b"k" * 32),
        run_worker=False,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        yield client


def _create_project(client: TestClient, name: str = "Canal Auditoria") -> dict[str, str]:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201
    project: dict[str, str] = response.json()
    return project


def _logs(client: TestClient, **params: str) -> list[dict[str, object]]:
    response = client.get("/api/v1/audit-logs", params={"limit": "200", **params})
    assert response.status_code == 200
    items: list[dict[str, object]] = response.json()["items"]
    return items


def test_project_lifecycle_writes_one_row_per_action(api_client: TestClient) -> None:
    project = _create_project(api_client)
    project_id = project["id"]
    api_client.patch(f"/api/v1/projects/{project_id}", json={"niche": "tecnologia"})
    api_client.post(f"/api/v1/projects/{project_id}/actions/archive")
    api_client.post(f"/api/v1/projects/{project_id}/actions/restore")
    api_client.delete(f"/api/v1/projects/{project_id}", params={"confirm": project["slug"]})

    actions = [row["action"] for row in _logs(api_client)]

    assert actions == [
        "project.create",
        "project.update",
        "project.archive",
        "project.restore",
        "project.delete",
    ]


def test_delete_row_survives_the_project(api_client: TestClient) -> None:
    project = _create_project(api_client)
    api_client.delete(f"/api/v1/projects/{project['id']}", params={"confirm": project["slug"]})

    (row,) = _logs(api_client, action="project.delete")

    assert row["project_id"] == project["id"]
    assert row["before"]["slug"] == project["slug"]  # type: ignore[index]


def test_filter_by_project_and_action(api_client: TestClient) -> None:
    first = _create_project(api_client, "Canal Um")
    _create_project(api_client, "Canal Dois")
    api_client.patch(f"/api/v1/projects/{first['id']}", json={"niche": "x"})

    rows = _logs(api_client, project_id=first["id"], action="project.update")

    assert len(rows) == 1
    assert rows[0]["project_id"] == first["id"]


def test_credentials_are_audited_without_the_secret(keyed_client: TestClient) -> None:
    api_client = keyed_client
    created = api_client.post(
        "/api/v1/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "Principal", "secret": CANARY},
    )
    assert created.status_code == 201
    credential_id = created.json()["id"]
    api_client.put(f"/api/v1/credentials/{credential_id}", json={"secret": CANARY + "-2"})
    api_client.delete(f"/api/v1/credentials/{credential_id}")

    rows = _logs(api_client)
    actions = [row["action"] for row in rows]
    dump = api_client.get("/api/v1/audit-logs", params={"limit": "200"}).text

    assert actions == ["credential.store", "credential.replace", "credential.delete"]
    assert CANARY not in dump
    assert rows[0]["after"] == {
        "scope_type": "global",
        "provider": "gemini",
        "kind": "api_key",
        "label": "Principal",
        "last4": "9999",
    }


def test_settings_put_and_delete_are_audited(api_client: TestClient) -> None:
    api_client.put("/api/v1/settings/ai", json={"temperature": 0.5})
    api_client.delete("/api/v1/settings/ai")

    put, delete = _logs(api_client)
    assert put["action"] == "settings.put"
    assert put["after"] == {"temperature": 0.5}
    assert delete["action"] == "settings.delete"
    assert delete["before"] == {"temperature": 0.5}


def test_cursor_pagination_walks_all_rows(api_client: TestClient) -> None:
    project = _create_project(api_client)
    for index in range(3):
        api_client.patch(f"/api/v1/projects/{project['id']}", json={"niche": f"n{index}"})

    seen: list[str] = []
    cursor: str | None = None
    while True:
        params = {"limit": "2"} | ({"cursor": cursor} if cursor else {})
        body = api_client.get("/api/v1/audit-logs", params=params).json()
        seen += [row["action"] for row in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert len(seen) == 4

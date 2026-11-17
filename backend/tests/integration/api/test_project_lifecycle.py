from fastapi.testclient import TestClient


def _project(client: TestClient, name: str = "Canal Um") -> dict[str, str]:
    body: dict[str, str] = client.post("/api/v1/projects", json={"name": name}).json()
    return body


def _actions(client: TestClient) -> list[str]:
    items = client.get("/api/v1/audit-logs", params={"limit": "200"}).json()["items"]
    return [row["action"] for row in items]


def test_archive_then_restore_changes_status_and_is_audited(full_client: TestClient) -> None:
    project = _project(full_client)

    archived = full_client.post(f"/api/v1/projects/{project['id']}/actions/archive")
    restored = full_client.post(f"/api/v1/projects/{project['id']}/actions/restore")

    assert archived.json()["status"] == "archived"
    assert restored.json()["status"] == "active"
    assert _actions(full_client)[-2:] == ["project.archive", "project.restore"]


def test_archiving_twice_is_an_invalid_transition(full_client: TestClient) -> None:
    project = _project(full_client)
    full_client.post(f"/api/v1/projects/{project['id']}/actions/archive")

    again = full_client.post(f"/api/v1/projects/{project['id']}/actions/archive")

    assert again.status_code == 409
    assert again.json()["code"] == "project.invalid_transition"


def test_project_settings_put_and_delete_round_trip(full_client: TestClient) -> None:
    project = _project(full_client)
    base = f"/api/v1/projects/{project['id']}/settings/ai"

    full_client.put(base, json={"model": "modelo-x"})
    resolved = full_client.get(base, params={"resolved": "true"}).json()
    deleted = full_client.delete(base)
    after = full_client.get(base, params={"resolved": "true"}).json()

    assert resolved["values"]["model"] == "modelo-x"
    assert resolved["origins"]["model"] == "project"
    assert deleted.status_code == 204
    assert after["origins"]["model"] != "project"
    assert _actions(full_client)[-2:] == ["settings.put", "settings.delete"]


def test_project_settings_of_one_project_do_not_leak_to_another(full_client: TestClient) -> None:
    first = _project(full_client, "Canal Um")
    second = _project(full_client, "Canal Dois")
    full_client.put(f"/api/v1/projects/{first['id']}/settings/ai", json={"model": "so-do-um"})

    other = full_client.get(
        f"/api/v1/projects/{second['id']}/settings/ai", params={"resolved": "true"}
    ).json()

    assert other["values"]["model"] != "so-do-um"


def test_unknown_project_is_404_on_every_project_route(full_client: TestClient) -> None:
    ghost = "00000000-0000-0000-0000-000000000000"

    for method, path in [
        ("get", f"/api/v1/projects/{ghost}"),
        ("get", f"/api/v1/projects/{ghost}/budgets"),
        ("get", f"/api/v1/projects/{ghost}/usage/summary"),
        ("get", f"/api/v1/projects/{ghost}/credentials"),
        ("get", f"/api/v1/projects/{ghost}/settings/ai"),
        ("get", f"/api/v1/projects/{ghost}/export"),
    ]:
        assert getattr(full_client, method)(path).status_code == 404, path


def test_export_never_contains_credentials(full_client: TestClient) -> None:
    project = _project(full_client)
    full_client.post(
        f"/api/v1/projects/{project['id']}/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "x", "secret": "CANARY-export-1"},
    )

    exported = full_client.get(f"/api/v1/projects/{project['id']}/export")

    assert exported.status_code == 200
    assert "CANARY-export-1" not in exported.text
    assert "credential" not in exported.text.lower()

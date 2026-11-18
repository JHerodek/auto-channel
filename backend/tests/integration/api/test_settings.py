from fastapi.testclient import TestClient


def _create_project(client: TestClient, name: str) -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201, response.text
    project_id: str = response.json()["id"]
    return project_id


def test_global_put_is_seen_in_project_resolution(api_client: TestClient) -> None:
    project_id = _create_project(api_client, "Canal Config")

    put = api_client.put("/api/v1/settings/ai", json={"temperature": 0.5})
    resolved = api_client.get(
        f"/api/v1/projects/{project_id}/settings/ai", params={"resolved": "true"}
    ).json()

    assert put.status_code == 200
    assert put.json()["version"] == 1
    assert resolved["values"]["temperature"] == 0.5
    assert resolved["origins"]["temperature"] == "global"
    assert resolved["origins"]["provider"] == "system"


def test_project_layer_overrides_global(api_client: TestClient) -> None:
    project_id = _create_project(api_client, "Canal Sobrescreve")
    api_client.put("/api/v1/settings/ai", json={"temperature": 0.5})

    api_client.put(f"/api/v1/projects/{project_id}/settings/ai", json={"model": "x"})
    resolved = api_client.get(
        f"/api/v1/projects/{project_id}/settings/ai", params={"resolved": "true"}
    ).json()

    assert resolved["values"]["model"] == "x"
    assert resolved["origins"]["model"] == "project"
    assert resolved["origins"]["temperature"] == "global"


def test_invalid_field_returns_422_with_errors(api_client: TestClient) -> None:
    response = api_client.put("/api/v1/settings/video", json={"fps": "abc"})

    assert response.status_code == 422
    body = response.json()
    assert body["code"] == "setting.invalid_value"
    assert body["errors"]
    assert body["errors"][0]["field"] == "fps"


def test_unknown_namespace_is_404(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/settings/nao_existe")

    assert response.status_code == 404
    assert response.json()["code"] == "setting.unknown_namespace"


def test_render_is_global_only(api_client: TestClient) -> None:
    project_id = _create_project(api_client, "Canal Render")

    response = api_client.put(f"/api/v1/projects/{project_id}/settings/render", json={"slots": 2})

    assert response.status_code == 422
    assert response.json()["code"] == "setting.scope_not_allowed"


def test_ai_local_limits_are_editable_and_null_means_no_limit(api_client: TestClient) -> None:
    put = api_client.put("/api/v1/settings/ai", json={"rpm": 12, "rpd": None})
    resolved = api_client.get("/api/v1/settings/ai", params={"resolved": "true"}).json()

    assert put.status_code == 200
    assert resolved["values"]["rpm"] == 12
    assert resolved["values"]["rpd"] is None  # vazio = sem limite local
    assert resolved["origins"]["rpd"] == "global"


def test_ai_local_limits_below_one_are_rejected(api_client: TestClient) -> None:
    for field in ("rpm", "rpd"):
        response = api_client.put("/api/v1/settings/ai", json={field: 0})

        assert response.status_code == 422
        body = response.json()
        assert body["code"] == "setting.invalid_value"
        assert body["errors"][0]["field"] == field

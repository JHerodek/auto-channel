from fastapi.testclient import TestClient


def _project(client: TestClient, slug: str) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal", "slug": slug})
    assert response.status_code in (200, 201)
    return str(response.json()["id"])


def _profile(name: str, *, is_default: bool = False) -> dict[str, object]:
    return {
        "name": name,
        "provider": "edge",
        "voice_id": "pt-BR-AntonioNeural",
        "is_default": is_default,
    }


def test_marking_second_profile_as_default_unmarks_the_first(api_client: TestClient) -> None:
    project = _project(api_client, "voz-padrao")
    base = f"/api/v1/projects/{project}/voice-profiles"
    first = api_client.post(base, json=_profile("Antônio", is_default=True)).json()
    second = api_client.post(base, json=_profile("Francisca")).json()

    response = api_client.patch(f"{base}/{second['id']}", json={"is_default": True})
    assert response.status_code == 200

    listed = {row["id"]: row for row in api_client.get(base).json()}
    assert listed[second["id"]]["is_default"] is True
    assert listed[first["id"]]["is_default"] is False


def test_creating_default_profile_unmarks_existing_default(api_client: TestClient) -> None:
    project = _project(api_client, "voz-nova")
    base = f"/api/v1/projects/{project}/voice-profiles"
    old = api_client.post(base, json=_profile("Antônio", is_default=True)).json()
    api_client.post(base, json=_profile("Nova", is_default=True))

    listed = {row["id"]: row for row in api_client.get(base).json()}
    assert listed[old["id"]]["is_default"] is False
    assert sum(row["is_default"] for row in listed.values()) == 1


def test_profile_from_another_project_is_404(api_client: TestClient) -> None:
    mine = _project(api_client, "voz-a")
    other = _project(api_client, "voz-b")
    created = api_client.post(f"/api/v1/projects/{other}/voice-profiles", json=_profile("X")).json()

    response = api_client.patch(
        f"/api/v1/projects/{mine}/voice-profiles/{created['id']}", json={"name": "Y"}
    )
    assert response.status_code == 404


def test_delete_profile(api_client: TestClient) -> None:
    project = _project(api_client, "voz-del")
    base = f"/api/v1/projects/{project}/voice-profiles"
    created = api_client.post(base, json=_profile("Antônio")).json()

    assert api_client.delete(f"{base}/{created['id']}").status_code == 204
    assert api_client.get(base).json() == []


def test_patch_with_null_required_field_is_ignored_not_a_server_error(
    api_client: TestClient,
) -> None:
    project = _project(api_client, "voz-null")
    base = f"/api/v1/projects/{project}/voice-profiles"
    created = api_client.post(base, json=_profile("Antônio")).json()

    response = api_client.patch(f"{base}/{created['id']}", json={"name": None, "rate": 1.2})

    assert response.status_code == 200
    assert response.json()["name"] == "Antônio"
    assert response.json()["rate"] == 1.2

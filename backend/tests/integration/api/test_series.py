"""Séries pela API (F3-T08): criar, renomear e alternar a playlist automática."""

from fastapi.testclient import TestClient


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono", "slug": "canal-sono"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_series_can_be_renamed_and_switched_to_auto_playlist(api_client: TestClient) -> None:
    project_id = _project(api_client)
    created = api_client.post(f"/api/v1/projects/{project_id}/series", json={"name": "Sono"})
    assert created.status_code == 201, created.text
    series_id = created.json()["id"]
    assert created.json()["auto_playlist"] is False
    assert created.json()["youtube_playlist_id"] is None

    patched = api_client.patch(
        f"/api/v1/projects/{project_id}/series/{series_id}",
        json={"name": "Sono em 3 passos", "auto_playlist": True},
    )

    assert patched.status_code == 200, patched.text
    assert patched.json()["name"] == "Sono em 3 passos"
    assert patched.json()["auto_playlist"] is True
    listed = api_client.get(f"/api/v1/projects/{project_id}/series")
    assert listed.json()[0]["auto_playlist"] is True


def test_series_of_another_project_is_not_found(api_client: TestClient) -> None:
    project_id = _project(api_client)
    created = api_client.post(f"/api/v1/projects/{project_id}/series", json={"name": "Sono"})
    other = api_client.post(
        "/api/v1/projects", json={"name": "Outro", "slug": "outro-canal"}
    ).json()["id"]

    response = api_client.patch(
        f"/api/v1/projects/{other}/series/{created.json()['id']}", json={"name": "Invadido"}
    )

    assert response.status_code == 404

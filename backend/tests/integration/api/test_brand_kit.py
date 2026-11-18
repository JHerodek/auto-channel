from fastapi.testclient import TestClient


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono", "slug": "canal-sono"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def test_put_then_get_is_symmetric(api_client: TestClient) -> None:
    project_id = _project(api_client)
    url = f"/api/v1/projects/{project_id}/brand-kit"
    body = {
        "colors": {"primary": "#ff5500", "text": "#ffffff", "background": "#000000"},
        "guidelines": "Tom leve, sem jargão.",
        "logo_asset_id": None,
    }
    assert api_client.put(url, json=body).status_code == 200
    got = api_client.get(url).json()
    assert got["colors"] == body["colors"]
    assert got["guidelines"] == body["guidelines"]


def test_get_without_a_kit_returns_the_defaults(api_client: TestClient) -> None:
    project_id = _project(api_client)
    got = api_client.get(f"/api/v1/projects/{project_id}/brand-kit").json()
    assert got["colors"]["primary"] == "#6c9bcf"


def test_invalid_color_is_422(api_client: TestClient) -> None:
    project_id = _project(api_client)
    response = api_client.put(
        f"/api/v1/projects/{project_id}/brand-kit",
        json={"colors": {"primary": "azul"}, "guidelines": "", "logo_asset_id": None},
    )
    assert response.status_code == 422

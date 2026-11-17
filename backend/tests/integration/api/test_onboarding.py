from fastapi.testclient import TestClient


def test_empty_database_is_not_completed(api_client: TestClient) -> None:
    response = api_client.get("/api/v1/system/onboarding")

    assert response.status_code == 200
    assert response.json() == {"has_gemini_key": False, "project_count": 0, "completed": False}


def test_completed_needs_key_and_project(api_client: TestClient) -> None:
    api_client.post(
        "/api/v1/credentials",
        json={
            "provider": "gemini",
            "kind": "api_key",
            "label": "Principal",
            "secret": "test-key-0000",
        },
    )
    api_client.post("/api/v1/projects", json={"name": "Canal Inicial"})

    body = api_client.get("/api/v1/system/onboarding").json()

    assert body == {"has_gemini_key": True, "project_count": 1, "completed": True}

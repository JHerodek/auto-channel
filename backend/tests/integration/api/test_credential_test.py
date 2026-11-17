from fastapi.testclient import TestClient


def test_gemini_without_tester_is_unsupported(api_client: TestClient) -> None:
    created = api_client.post(
        "/api/v1/credentials",
        json={
            "provider": "gemini",
            "kind": "api_key",
            "label": "P",
            "secret": "AIzaSy-test-key-abcdef-0000",
        },
    ).json()

    response = api_client.post(f"/api/v1/credentials/{created['id']}/test")

    assert response.status_code == 200
    assert response.json() == {"status": "unsupported"}

import uuid

from fastapi.testclient import TestClient


def test_unknown_job_is_404(api_client: TestClient) -> None:
    response = api_client.get(f"/api/v1/jobs/{uuid.uuid4()}")
    assert response.status_code == 404
    assert response.json()["code"] == "job.not_found"

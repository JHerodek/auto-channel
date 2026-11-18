"""Fumaça do E2E (F1-T29, passo 1): o app sobe, responde e o worker executa um job."""

from fastapi.testclient import TestClient

from tests.e2e.conftest import wait_for


def test_app_answers_and_worker_runs_a_job(e2e_client: TestClient) -> None:
    assert e2e_client.get("/healthz").status_code == 200

    accepted = e2e_client.post("/api/v1/system/test-job", json={"count": 1, "seconds": 0})
    assert accepted.status_code == 202, accepted.text
    job_id = accepted.json()["job_ids"][0]

    def succeeded() -> str | None:
        body = e2e_client.get(f"/api/v1/jobs/{job_id}").json()
        if body["status"] in {"failed", "dead"}:
            raise AssertionError(f"job terminou em {body['status']}: {body.get('error')}")
        return body["status"] if body["status"] == "succeeded" else None

    assert wait_for(succeeded, timeout=60) == "succeeded"

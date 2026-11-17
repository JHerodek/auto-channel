import uuid

import pytest
from fastapi.testclient import TestClient

from autochannel.api.credentials import testers

CANARY = "CANARY-secret-9999"


def _project(client: TestClient, name: str) -> str:
    project_id: str = client.post("/api/v1/projects", json={"name": name}).json()["id"]
    return project_id


def _credential(client: TestClient, project_id: str) -> str:
    created = client.post(
        f"/api/v1/projects/{project_id}/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "Do projeto", "secret": CANARY},
    )
    assert created.status_code == 201
    credential_id: str = created.json()["id"]
    return credential_id


def test_other_project_cannot_replace_test_or_delete_a_credential(full_client: TestClient) -> None:
    owner = _project(full_client, "Canal Dono")
    intruder = _project(full_client, "Canal Intruso")
    credential_id = _credential(full_client, owner)
    base = f"/api/v1/projects/{intruder}/credentials/{credential_id}"

    replaced = full_client.put(base, json={"secret": "outro-segredo"})
    tested = full_client.post(f"{base}/test")
    deleted = full_client.delete(base)

    assert replaced.status_code == 404
    assert tested.status_code == 404
    assert deleted.status_code == 404
    still_there = full_client.get(f"/api/v1/projects/{owner}/credentials").json()
    assert [item["id"] for item in still_there] == [credential_id]


def test_credentials_listing_is_scoped_to_the_project(full_client: TestClient) -> None:
    first = _project(full_client, "Canal Um")
    second = _project(full_client, "Canal Dois")
    _credential(full_client, first)

    assert full_client.get(f"/api/v1/projects/{second}/credentials").json() == []
    assert full_client.get("/api/v1/credentials").json() == []


def test_global_route_cannot_touch_a_project_credential(full_client: TestClient) -> None:
    credential_id = _credential(full_client, _project(full_client, "Canal Dono"))

    assert full_client.delete(f"/api/v1/credentials/{credential_id}").status_code == 404
    assert (
        full_client.put(f"/api/v1/credentials/{credential_id}", json={"secret": "x"}).status_code
        == 404
    )


def test_unknown_credential_is_404_on_project_route(full_client: TestClient) -> None:
    project = _project(full_client, "Canal Um")

    response = full_client.post(f"/api/v1/projects/{project}/credentials/{uuid.uuid4()}/test")

    assert response.status_code == 404


def test_failing_tester_is_a_502_and_the_attempt_is_audited(
    full_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(secret: str) -> None:
        raise ConnectionError("rede caiu: https://x.test/?key=" + secret)

    monkeypatch.setitem(testers.TESTERS, "gemini", broken)
    project = _project(full_client, "Canal Um")
    credential_id = _credential(full_client, project)

    response = full_client.post(f"/api/v1/projects/{project}/credentials/{credential_id}/test")
    audit = full_client.get("/api/v1/audit-logs", params={"action": "credential.test"}).json()

    assert response.status_code == 502
    assert response.json()["code"] == "credential.test_failed"
    assert CANARY not in response.text
    (row,) = audit["items"]
    assert row["after"] == {"provider": "gemini", "status": "failed"}
    assert CANARY not in str(audit)

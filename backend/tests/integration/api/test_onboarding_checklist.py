"""Checklist "Primeiro vídeo" e preferências do tour (F1-T32, passo 1)."""

from fastapi.testclient import TestClient

from tests.integration.api.test_compliance import _project


def test_empty_install_has_nothing_done(full_client: TestClient) -> None:
    body = full_client.get("/api/v1/onboarding/checklist").json()

    assert body["done_count"] == 0
    assert body["total"] == 6
    assert body["next_key"] == "gemini_key"


def test_key_and_project_bring_it_to_two_of_six(full_client: TestClient) -> None:
    stored = full_client.post(
        "/api/v1/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "Teste", "secret": "test-key-0000"},
    )
    assert stored.status_code == 201, stored.text
    _project(full_client)

    body = full_client.get("/api/v1/onboarding/checklist").json()

    assert body["done_count"] == 2
    assert [item["key"] for item in body["items"] if item["done"]] == [
        "gemini_key",
        "project_created",
    ]
    assert body["next_key"] == "idea_approved"


def test_tour_and_help_preferences_are_saved_and_returned(full_client: TestClient) -> None:
    patched = full_client.patch(
        "/api/v1/me",
        json={"tour_completed_at": "2026-11-18T12:00:00Z", "help_seen": ["fila", "ideias"]},
    )
    assert patched.status_code == 200, patched.text

    me = full_client.get("/api/v1/me").json()

    assert me["tour_completed_at"].startswith("2026-11-18T12:00:00")
    assert me["help_seen"] == ["fila", "ideias"]

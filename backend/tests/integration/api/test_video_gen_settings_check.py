"""Ação de teste do ComfyUI na API de configurações (F3-T26, passo 2)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from autochannel.api.settings import router as settings_router


def test_test_comfyui_returns_the_connection_report(
    api_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[str, str, bool]] = []

    async def fake_check(url: str, workflow: str, *, allow_remote: bool = False) -> dict[str, Any]:
        calls.append((url, workflow, allow_remote))
        return {"reachable": True, "devices": [], "warnings": ["low_vram"]}

    monkeypatch.setattr(settings_router, "check_connection", fake_check)

    response = api_client.post(
        "/api/v1/settings/video_gen/actions/test-comfyui",
        json={"url": "http://127.0.0.1:8188"},
    )

    assert response.status_code == 200, response.text
    assert response.json()["warnings"] == ["low_vram"]
    assert calls == [("http://127.0.0.1:8188", "wan22_5b_t2v@v1", False)]


def test_remote_url_is_refused_by_the_policy(api_client: TestClient) -> None:
    response = api_client.post(
        "/api/v1/settings/video_gen/actions/test-comfyui",
        json={"url": "http://evil.example"},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "comfy.url_not_allowed"


def test_metadata_address_is_refused_even_if_the_body_asks_for_remote(
    api_client: TestClient,
) -> None:
    response = api_client.post(
        "/api/v1/settings/video_gen/actions/test-comfyui",
        json={"url": "http://169.254.169.254", "allow_remote": True},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "comfy.url_not_allowed"


def test_body_cannot_enable_remote_hosts(api_client: TestClient) -> None:
    response = api_client.post(
        "/api/v1/settings/video_gen/actions/test-comfyui",
        json={"url": "http://evil.example", "allow_remote": True},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "comfy.url_not_allowed"

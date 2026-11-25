"""Versões por autosave e restauração da timeline (F3-T11b, passo 3)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from autochannel.api import timeline as timeline_api
from tests.integration.api.test_compliance import _project, _seed_review
from tests.integration.api.test_timeline_ops import _seed_render


def test_ten_operations_open_version_two_and_restore_brings_back_version_one(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)

    # Dez aparas de 1 quadro no clipe c1: a 10ª operação congela a versão 1 e abre a 2.
    last = None
    for _ in range(10):
        response = api_client.post(
            f"{base}/ops",
            json={
                "base_version": 1,
                "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -1},
            },
        )
        assert response.status_code == 200, response.text
        last = response.json()
    assert last is not None
    assert last["version"] == 2
    assert last["document"]["clips"][0]["frame_count"] == 92

    # Mais uma aparagem na versão 2 (91 quadros): restaurar a 1 deve trazer 92, não 91.
    after = api_client.post(
        f"{base}/ops",
        json={"base_version": 2, "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -1}},
    ).json()
    assert after["version"] == 2
    assert after["document"]["clips"][0]["frame_count"] == 91

    versions = api_client.get(f"{base}/versions").json()
    assert [(v["version"], v["is_current"]) for v in versions] == [(2, True), (1, False)]

    restored = api_client.post(
        f"{base}/versions/1/actions/restore", json={"base_version": 2}
    ).json()
    assert restored["version"] == 3
    assert restored["document"]["clips"][0]["frame_count"] == 92
    assert restored["can_undo"] is False


def test_restoring_a_missing_version_is_404(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)

    response = api_client.post(f"{base}/versions/99/actions/restore", json={"base_version": 1})

    assert response.status_code == 404
    assert response.json()["code"] == "timeline.version_not_found"


def _ten_trims(api_client: TestClient, base: str) -> None:
    """Dez aparas de 1 quadro em c1: congelam a versão 1 (com as dez no registro) e abrem a 2."""
    for _ in range(10):
        response = api_client.post(
            f"{base}/ops",
            json={
                "base_version": 1,
                "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -1},
            },
        )
        assert response.status_code == 200, response.text


def test_restore_requires_the_current_base_version(api_client: TestClient, tmp_path: Path) -> None:
    """Regressão: restaurar sem `base_version` passava por cima de uma edição não vista."""
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)
    _ten_trims(api_client, base)

    missing = api_client.post(f"{base}/versions/1/actions/restore")
    stale = api_client.post(f"{base}/versions/1/actions/restore", json={"base_version": 1})

    assert missing.status_code == 422
    assert stale.status_code == 409
    assert stale.json()["code"] == "timeline.stale"


class _FrozenClock:
    """Relógio da API do editor parado em `now`; o teste o avança à mão."""

    def __init__(self) -> None:
        self.now = datetime(2026, 11, 25, 12, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


def _trim(api_client: TestClient, base: str, version: int) -> dict[str, Any]:
    response = api_client.post(
        f"{base}/ops",
        json={
            "base_version": version,
            "op": {"op": "trim", "clip": "c1", "edge": "end", "delta": -1},
        },
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def test_autosave_measures_inactivity_since_the_last_operation(
    api_client: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regressão: os 30 s contavam desde a criação da versão; em edição contínua cada operação
    depois de 30 s abria uma versão nova. Agora só uma pausa de 30 s congela a versão."""
    clock = _FrozenClock()
    monkeypatch.setattr(timeline_api, "utcnow", clock)
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_render(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/timeline"
    api_client.get(base)

    # edição contínua: 8 aparas, uma a cada 5 s (40 s desde a criação da versão)
    for _ in range(8):
        clock.now += timedelta(seconds=5)
        assert _trim(api_client, base, 1)["version"] == 1

    # pausa de 31 s: a operação seguinte congela a versão 1 como estava (8 aparas)
    clock.now += timedelta(seconds=31)
    after_pause = _trim(api_client, base, 1)
    assert after_pause["version"] == 2
    assert after_pause["document"]["clips"][0]["frame_count"] == 102 - 9

    restored = api_client.post(
        f"{base}/versions/1/actions/restore", json={"base_version": 2}
    ).json()
    assert restored["document"]["clips"][0]["frame_count"] == 102 - 8

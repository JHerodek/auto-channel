"""Endpoints da medição (F2-T07, passo 3). Sem FFmpeg: o resultado da medição é fixo."""

import json
import sqlite3
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.api.v1 import system
from autochannel.db.engine import create_engine
from autochannel.db.migrate import upgrade_to_head
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL

KEK = b"B" * 32


def _client(db: Path) -> TestClient:
    security = build_security_settings(8000)
    app = create_app(
        security,
        engine=create_engine(f"sqlite+aiosqlite:///{db.as_posix()}"),
        kek_provider=StaticKekProvider(KEK),
        run_worker=False,
    )
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", security.token)
    return client


def _settings(db: Path, namespace: str) -> dict[str, Any]:
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "select value from settings where namespace = ? and scope_type = 'global'",
            (namespace,),
        ).fetchone()
    return json.loads(row[0]) if row else {}


@pytest.fixture
def db(tmp_path: Path) -> Path:
    path = tmp_path / "autochannel.db"
    upgrade_to_head(f"sqlite+aiosqlite:///{path.as_posix()}")
    return path


def test_apply_without_measurement_is_refused(db: Path) -> None:
    with _client(db) as client:
        response = client.post("/api/v1/system/benchmark/actions/apply")

    assert response.status_code == 409


def test_apply_writes_render_and_video_settings(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fast = SimpleNamespace(result={"realtime_factor": 3.0, "cpu_count": 12, "ram_gb": 16.0})

    async def last(_session: object) -> SimpleNamespace:
        return fast

    monkeypatch.setattr(system, "_last_benchmark", last)

    with _client(db) as client:
        response = client.post("/api/v1/system/benchmark/actions/apply")

    assert response.status_code == 200
    applied = response.json()["applied"]
    assert applied["video"] == {"resolution": "1080p"}
    assert _settings(db, "video")["resolution"] == "1080p"
    assert _settings(db, "render")["preset"] == "veryfast"
    assert _settings(db, "render")["slots"] == 2


def test_benchmark_without_result_enqueues_an_ffmpeg_job(db: Path) -> None:
    with _client(db) as client:
        response = client.get("/api/v1/system/benchmark")

    assert response.status_code == 202
    with sqlite3.connect(db) as conn:
        row = conn.execute(
            "select type, required_capability, status from jobs where type = 'system.benchmark'"
        ).fetchone()
    assert row == ("system.benchmark", "ffmpeg", "queued")

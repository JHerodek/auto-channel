import sqlite3
import time
import uuid
from pathlib import Path
from typing import cast

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine

import autochannel.jobs.handlers_dev  # noqa: F401  (registra test.echo e test.sleep)
from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from tests.conftest import LOCAL_BASE_URL


def test_test_job_is_404_outside_dev(api_client: TestClient) -> None:
    response = api_client.post("/api/v1/system/test-job", json={"count": 3, "seconds": 2})

    assert response.status_code == 404
    assert response.json()["code"] == "system.not_found"


def test_test_job_in_dev_enqueues_and_returns_ids(api_client: TestClient) -> None:
    cast(FastAPI, api_client.app).state.deploy_profile = "dev"

    response = api_client.post("/api/v1/system/test-job", json={"count": 3, "seconds": 2})

    assert response.status_code == 202
    assert len(response.json()["job_ids"]) == 3


def test_running_worker_completes_the_test_job(
    tmp_path: Path, local_security: SecuritySettings
) -> None:
    """Critério da F0-T15: POST /system/test-job e o worker conclui o job."""
    db_file = tmp_path / "e2e.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    app = create_app(
        local_security,
        engine=create_engine(f"sqlite+aiosqlite:///{db_file}"),
        run_worker=True,
    )
    app.state.deploy_profile = "dev"

    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        response = client.post("/api/v1/system/test-job", json={"count": 1, "seconds": 0})
        job_id = uuid.UUID(response.json()["job_ids"][0]).hex
        status = ""
        for _ in range(250):
            with sqlite3.connect(db_file) as conn:
                row = conn.execute("SELECT status FROM jobs WHERE id = ?", (job_id,)).fetchone()
            status = row[0] if row else ""
            if status == "succeeded":
                break
            time.sleep(0.02)

    assert response.status_code == 202
    assert status == "succeeded"

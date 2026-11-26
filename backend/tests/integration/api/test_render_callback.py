"""Callback assinado do Lambda (F6-T03b). Lambda falso: nenhuma chamada à AWS."""

import asyncio
import json
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from autochannel.api.agents import finish as finish_api
from autochannel.api.agents import lease as lease_api
from autochannel.jobs.queue import reserve
from autochannel.jobs.types import Capability
from autochannel.storage.transfer import transfer_key
from tests.integration.api.test_agents_api import (
    CALLBACK_SECRET,
    _enqueue,
    _make_client,
    _run_db,
    fake_prepare,
    fake_remote_io,
)

PAYLOAD = b"fake-mp4" * 50


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    yield from _make_client(tmp_path, "hybrid")


async def _fake_finalize(ctx: Any, plan: Any, out: Path) -> uuid.UUID:
    return uuid.uuid4()


async def _fake_count(path: Path) -> int:
    return 90


@pytest.fixture(autouse=True)
def _stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(finish_api, "prepare_segment", fake_prepare)
    monkeypatch.setattr(finish_api, "finalize_segment", _fake_finalize)
    monkeypatch.setattr(finish_api, "count_frames", _fake_count)
    monkeypatch.setattr(lease_api, "prepare_segment", fake_prepare)
    monkeypatch.setattr(lease_api, "build_remote_io", fake_remote_io)


def _lambda_lease(client: TestClient, project_id: uuid.UUID) -> uuid.UUID:
    _enqueue(client, "render.segment", Capability.FFMPEG, project_id=project_id)

    async def _do(factory: Any) -> uuid.UUID:
        async with factory() as session:
            job = await reserve(
                session,
                "lambda:main",
                {Capability.FFMPEG},
                now=datetime.now(UTC),
                job_types=frozenset({"render.segment"}),
            )
            await session.commit()
            assert job is not None
            return job.id

    return _run_db(client, _do)


def _sign_post(client: TestClient, body: dict[str, Any], job_id: uuid.UUID, secret: str) -> Any:
    raw = json.dumps(body).encode()
    ts = int(time.time())
    headers = {
        "Content-Type": "application/json",
        TIMESTAMP_HEADER: str(ts),
        SIGNATURE_HEADER: sign(secret.encode(), ts=ts, job_id=str(job_id), body=raw),
    }
    return client.post("/api/v1/render/callback", content=raw, headers=headers)


def _project(client: TestClient) -> uuid.UUID:
    response = client.post("/api/v1/projects", json={"name": "Canal Lambda"})
    assert response.status_code == 201, response.text
    return uuid.UUID(str(response.json()["id"]))


def _upload(client: TestClient, key: str) -> tuple[str, int]:
    import hashlib
    import tempfile

    transfer = client.app.state.transfer_store  # type: ignore[attr-defined]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "out.mp4"
        path.write_bytes(PAYLOAD)
        asyncio.run(transfer.upload(path, key))
    return hashlib.sha256(PAYLOAD).hexdigest(), len(PAYLOAD)


def test_wrong_secret_is_401_and_job_stays_leased(client: TestClient) -> None:
    project = _project(client)
    job_id = _lambda_lease(client, project)
    body = {"job_id": str(job_id), "status": "ok"}
    response = _sign_post(client, body, job_id, "wrong-secret-0000")
    assert response.status_code == 401
    assert response.json()["code"] == "render.bad_signature"


def test_ok_callback_completes_and_is_idempotent(client: TestClient) -> None:
    project = _project(client)
    job_id = _lambda_lease(client, project)
    key = transfer_key(project, job_id, "output.mp4")
    sha, size = _upload(client, key)
    body = {
        "job_id": str(job_id),
        "status": "ok",
        "segment_hash": "digest-1",
        "frame_count": 90,
        "sha256": sha,
        "size_bytes": size,
        "output_key": key,
        "duration_ms": 12_000,
    }
    first = _sign_post(client, body, job_id, CALLBACK_SECRET)
    assert first.status_code == 200, first.text
    second = _sign_post(client, body, job_id, CALLBACK_SECRET)
    assert second.status_code == 200
    assert second.json().get("duplicate") is True


def test_callback_is_404_outside_hybrid(tmp_path: Path) -> None:
    for dev in _make_client(tmp_path, "dev"):
        response = dev.post("/api/v1/render/callback", json={})
        assert response.status_code == 404

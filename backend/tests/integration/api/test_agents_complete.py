"""`complete` e `fail` assinados do agente (F6-T01b). Render real fica fora: o plano é falso."""

import asyncio
import base64
import hashlib
import json
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from autochannel.api.agents import finish as finish_api
from autochannel.api.agents import lease as lease_api
from autochannel.jobs.types import Capability
from autochannel.storage.transfer import transfer_key
from tests.integration.api.test_agents_api import (
    _create_agent,
    _enqueue,
    _lease,
    _make_client,
    fake_prepare,
    fake_remote_io,
)

PAYLOAD_BYTES = b"fake-mp4-bytes" * 100


@pytest.fixture
def client(tmp_path: Path) -> Iterator[TestClient]:
    yield from _make_client(tmp_path, "hybrid")


async def _fake_finalize(ctx: Any, plan: Any, out: Path) -> uuid.UUID:
    return uuid.uuid4()


async def _fake_count(path: Path) -> int:
    return 90


@pytest.fixture(autouse=True)
def _finish_stubs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(finish_api, "prepare_segment", fake_prepare)
    monkeypatch.setattr(finish_api, "finalize_segment", _fake_finalize)
    monkeypatch.setattr(finish_api, "count_frames", _fake_count)
    monkeypatch.setattr(lease_api, "prepare_segment", fake_prepare)
    monkeypatch.setattr(lease_api, "build_remote_io", fake_remote_io)


def _project_id(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Agente"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _upload_output(client: TestClient, key: str) -> tuple[str, int]:
    """Simula o PUT do agente: grava a saída na área de troca (S3 falso, sob moto)."""
    import tempfile

    transfer = client.app.state.transfer_store  # type: ignore[attr-defined]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "out.mp4"
        path.write_bytes(PAYLOAD_BYTES)
        asyncio.run(transfer.upload(path, key))
    return hashlib.sha256(PAYLOAD_BYTES).hexdigest(), len(PAYLOAD_BYTES)


def _signed(
    client: TestClient,
    agent: dict[str, Any],
    job_id: uuid.UUID,
    body: dict[str, Any],
    *,
    ts: int | None = None,
    key: bytes | None = None,
) -> dict[str, str]:
    raw = json.dumps(body).encode()
    when = int(time.time()) if ts is None else ts
    secret = key if key is not None else base64.b64decode(agent["signing_key"])
    signature = sign(secret, ts=when, job_id=str(job_id), body=raw)
    return {
        "Authorization": f"Bearer {agent['token']}",
        "Content-Type": "application/json",
        TIMESTAMP_HEADER: str(when),
        SIGNATURE_HEADER: signature,
    }


def _post_signed(
    client: TestClient,
    path: str,
    job_id: uuid.UUID,
    agent: dict[str, Any],
    body: dict[str, Any],
    **kw: Any,
) -> Any:
    raw = json.dumps(body).encode()
    headers = _signed(client, agent, job_id, body, **kw)
    return client.post(path, content=raw, headers=headers)


def _setup_leased_job(client: TestClient) -> tuple[dict[str, Any], uuid.UUID, str]:
    agent = _create_agent(client)
    project_id = _project_id(client)
    job_id = _enqueue(client, "render.segment", Capability.FFMPEG, project_id=uuid.UUID(project_id))
    lease = _lease(client, agent["token"])
    assert lease.status_code == 200, lease.text
    return agent, job_id, project_id


def test_complete_is_accepted_and_repeat_is_idempotent(client: TestClient) -> None:
    agent, job_id, project_id = _setup_leased_job(client)
    key = transfer_key(uuid.UUID(project_id), job_id, "output.mp4")
    sha, size = _upload_output(client, key)
    body = {
        "segment_hash": "digest-1",
        "frame_count": 90,
        "sha256": sha,
        "size_bytes": size,
        "output_key": key,
    }
    first = _post_signed(client, f"/api/v1/agents/jobs/{job_id}/complete", job_id, agent, body)
    assert first.status_code == 200, first.text
    second = _post_signed(client, f"/api/v1/agents/jobs/{job_id}/complete", job_id, agent, body)
    assert second.status_code == 200


def test_bad_signature_is_401_and_job_stays_leased(client: TestClient) -> None:
    agent, job_id, project_id = _setup_leased_job(client)
    key = transfer_key(uuid.UUID(project_id), job_id, "output.mp4")
    sha, size = _upload_output(client, key)
    body = {
        "segment_hash": "digest-1",
        "frame_count": 90,
        "sha256": sha,
        "size_bytes": size,
        "output_key": key,
    }
    wrong = b"w" * 32
    response = _post_signed(
        client, f"/api/v1/agents/jobs/{job_id}/complete", job_id, agent, body, key=wrong
    )
    assert response.status_code == 401
    assert response.json()["code"] == "agent.bad_signature"
    heartbeat = client.post(
        f"/api/v1/agents/jobs/{job_id}/heartbeat",
        json={"progress": 0.5},
        headers={"Authorization": f"Bearer {agent['token']}"},
    )
    assert heartbeat.status_code == 200


def test_stale_timestamp_is_refused(client: TestClient) -> None:
    agent, job_id, project_id = _setup_leased_job(client)
    key = transfer_key(uuid.UUID(project_id), job_id, "output.mp4")
    sha, size = _upload_output(client, key)
    body = {
        "segment_hash": "digest-1",
        "frame_count": 90,
        "sha256": sha,
        "size_bytes": size,
        "output_key": key,
    }
    response = _post_signed(
        client,
        f"/api/v1/agents/jobs/{job_id}/complete",
        job_id,
        agent,
        body,
        ts=int(time.time()) - 400,
    )
    assert response.status_code == 401


def test_output_key_of_another_job_is_422(client: TestClient) -> None:
    agent, job_id, project_id = _setup_leased_job(client)
    other_key = transfer_key(uuid.UUID(project_id), uuid.uuid4(), "output.mp4")
    body = {
        "segment_hash": "digest-1",
        "frame_count": 90,
        "sha256": "a" * 64,
        "size_bytes": 1,
        "output_key": other_key,
    }
    response = _post_signed(client, f"/api/v1/agents/jobs/{job_id}/complete", job_id, agent, body)
    assert response.status_code == 422
    assert response.json()["code"] == "agent.output_mismatch"


def test_wrong_sha256_is_422(client: TestClient) -> None:
    agent, job_id, project_id = _setup_leased_job(client)
    key = transfer_key(uuid.UUID(project_id), job_id, "output.mp4")
    _sha, size = _upload_output(client, key)
    body = {
        "segment_hash": "digest-1",
        "frame_count": 90,
        "sha256": "b" * 64,
        "size_bytes": size,
        "output_key": key,
    }
    response = _post_signed(client, f"/api/v1/agents/jobs/{job_id}/complete", job_id, agent, body)
    assert response.status_code == 422
    assert response.json()["code"] == "agent.output_mismatch"


def test_fail_is_signed_and_accepted(client: TestClient) -> None:
    agent, job_id, _project_id = _setup_leased_job(client)
    body = {"code": "ffmpeg_error", "message": "boom", "retryable": True}
    response = _post_signed(client, f"/api/v1/agents/jobs/{job_id}/fail", job_id, agent, body)
    assert response.status_code == 200
    assert response.json() == {"status": "failed"}

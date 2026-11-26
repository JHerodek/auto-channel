"""`complete` e `fail` assinados do agente (F6-T01b, passo 4), sobre S3 falso (moto)."""

import asyncio
import hashlib
import json
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.render_segment import RenderSegment
from tests.conftest import HYBRID_BASE_URL
from tests.integration.agent.support import (
    AGENT_BUCKET,
    SECURITY,
    app_state,
    call,
    create_agent,
    hybrid_client,
    lease,
    render_video,
    seed,
    signed_post,
)


async def _job_state(factory: async_sessionmaker[AsyncSession], job_id: str) -> dict[str, Any]:
    async with factory() as session:
        job = await session.get(Job, uuid.UUID(job_id))
        assert job is not None
        run_after = job.run_after
        if run_after is not None and run_after.tzinfo is None:
            run_after = run_after.replace(tzinfo=UTC)
        return {"status": job.status, "run_after": run_after}


async def _counts(factory: async_sessionmaker[AsyncSession]) -> tuple[int, int]:
    async with factory() as session:
        segments = await session.scalar(select(func.count()).select_from(RenderSegment))
        assets = await session.scalar(
            select(func.count()).select_from(Asset).where(Asset.kind == "segment")
        )
        return int(segments or 0), int(assets or 0)


def _leased(client: Any, tmp_path: Path, agent_name: str = "pc-da-sala") -> dict[str, Any]:
    token, key = create_agent(client, agent_name)
    project_id, job_id = seed(client, tmp_path, caption=None)
    response = lease(client, token)
    assert response.status_code == 200, response.text
    body = response.json()
    return {
        "token": token,
        "key": key,
        "project_id": str(project_id),
        "job_id": str(job_id),
        "lease": body,
        "output_key": body["output"]["key"],
    }


def _produce(client: Any, tmp_path: Path, ctx: dict[str, Any]) -> dict[str, Any]:
    """Faz o que o agente faria: renderiza e envia a saída para a URL/chave da área de troca."""
    out = tmp_path / "agent-out.mp4"
    call(client, render_video, out, 47)
    data = out.read_bytes()
    body = {
        "segment_hash": ctx["lease"]["expect"]["segment_hash"],
        "frame_count": 47,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
        "output_key": ctx["output_key"],
    }
    ctx["data"] = data
    ctx["body"] = body
    return ctx


def _upload(s3: Any, ctx: dict[str, Any]) -> None:
    s3.put_object(Bucket=AGENT_BUCKET, Key=ctx["output_key"], Body=ctx["data"])


def test_complete_happy_path_stores_segment_and_cleans_the_area(
    tmp_path: Path, agent_s3: Any
) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        response = signed_post(
            client, ctx["key"], "complete", ctx["job_id"], ctx["body"], token=ctx["token"]
        )
        assert response.status_code == 200, response.text
        assert response.json() == {"status": "completed"}

        state = call(client, _job_state, app_state(client).session_factory, ctx["job_id"])
        assert state["status"] == "succeeded"
        segments, assets = call(client, _counts, app_state(client).session_factory)
        assert (segments, assets) == (1, 1)

        remaining = agent_s3.list_objects_v2(
            Bucket=AGENT_BUCKET, Prefix=f"render/{ctx['project_id']}/"
        )
        assert "Contents" not in remaining


def test_bad_signature_is_401_and_the_job_stays_leased(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        response = signed_post(
            client,
            ctx["key"],
            "complete",
            ctx["job_id"],
            ctx["body"],
            token=ctx["token"],
            signature="0" * 64,
        )
        assert response.status_code == 401
        assert response.json()["code"] == "agent.bad_signature"
        state = call(client, _job_state, app_state(client).session_factory, ctx["job_id"])
        assert state["status"] == "leased"


def test_stale_timestamp_is_rejected(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        response = signed_post(
            client,
            ctx["key"],
            "complete",
            ctx["job_id"],
            ctx["body"],
            token=ctx["token"],
            ts=int(datetime.now(UTC).timestamp()) - 600,
        )
        assert response.status_code == 401
        assert response.json()["code"] == "agent.bad_signature"


def test_output_key_of_another_job_is_422(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        other = f"render/{ctx['project_id']}/{uuid.uuid4()}/output.mp4"
        ctx["body"]["output_key"] = other
        response = signed_post(
            client, ctx["key"], "complete", ctx["job_id"], ctx["body"], token=ctx["token"]
        )
        assert response.status_code == 422
        assert response.json()["code"] == "agent.output_mismatch"


def test_sha256_divergence_is_422_and_nothing_is_stored(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        ctx["body"]["sha256"] = "0" * 64
        response = signed_post(
            client, ctx["key"], "complete", ctx["job_id"], ctx["body"], token=ctx["token"]
        )
        assert response.status_code == 422
        assert response.json()["code"] == "agent.output_mismatch"
        state = call(client, _job_state, app_state(client).session_factory, ctx["job_id"])
        assert state["status"] == "leased"
        assert call(client, _counts, app_state(client).session_factory) == (0, 0)


def test_duplicate_complete_has_one_effect(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        first = signed_post(
            client, ctx["key"], "complete", ctx["job_id"], ctx["body"], token=ctx["token"]
        )
        second = signed_post(
            client, ctx["key"], "complete", ctx["job_id"], ctx["body"], token=ctx["token"]
        )
        assert first.status_code == 200
        assert second.status_code == 200
        assert second.json() == {"status": "already_completed"}
        assert call(client, _counts, app_state(client).session_factory) == (1, 1)


def test_another_agent_cannot_complete_the_job(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        other_token, other_key = create_agent(client, "pc-do-quarto")
        response = signed_post(
            client, other_key, "complete", ctx["job_id"], ctx["body"], token=other_token
        )
        assert response.status_code == 409
        assert response.json()["code"] == "jobs.lease_lost"


def test_retryable_fail_goes_back_to_the_queue_with_a_delay(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _leased(client, tmp_path)
        response = signed_post(
            client,
            ctx["key"],
            "fail",
            ctx["job_id"],
            {"code": "ffmpeg_error", "message": "saiu com código 1", "retryable": True},
            token=ctx["token"],
        )
        assert response.status_code == 200, response.text
        state = call(client, _job_state, app_state(client).session_factory, ctx["job_id"])
        assert state["status"] == "queued"
        assert state["run_after"] is not None
        assert state["run_after"] > datetime.now(UTC)


def test_permanent_fail_marks_the_job_failed(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _leased(client, tmp_path)
        response = signed_post(
            client,
            ctx["key"],
            "fail",
            ctx["job_id"],
            {"code": "render.frame_mismatch", "message": "quadros", "retryable": False},
            token=ctx["token"],
        )
        assert response.status_code == 200, response.text
        state = call(client, _job_state, app_state(client).session_factory, ctx["job_id"])
        assert state["status"] == "failed"


def test_fail_with_bad_signature_is_401(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _leased(client, tmp_path)
        response = signed_post(
            client,
            ctx["key"],
            "fail",
            ctx["job_id"],
            {"code": "x", "message": "", "retryable": True},
            token=ctx["token"],
            signature="f" * 64,
        )
        assert response.status_code == 401


def test_segment_hash_from_the_wrong_render_is_422(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        ctx["body"]["segment_hash"] = "a" * 64
        response = signed_post(
            client, ctx["key"], "complete", ctx["job_id"], ctx["body"], token=ctx["token"]
        )
        assert response.status_code == 422
        assert response.json()["code"] == "agent.segment_mismatch"


async def _complete_concurrently(client: Any, ctx: dict[str, Any]) -> list[str]:
    """Dois `complete` assinados do mesmo job, no mesmo loop, sem ordem entre eles."""
    raw = json.dumps(ctx["body"], separators=(",", ":"), sort_keys=True).encode()
    ts = int(time.time())
    headers = {
        "Authorization": f"Bearer {ctx['token']}",
        "Content-Type": "application/json",
        TIMESTAMP_HEADER: str(ts),
        SIGNATURE_HEADER: sign(ctx["key"], ts=ts, job_id=ctx["job_id"], body=raw),
    }
    url = f"/api/v1/agents/jobs/{ctx['job_id']}/complete"
    transport = httpx.ASGITransport(app=client.app)
    async with httpx.AsyncClient(
        transport=transport,
        base_url=HYBRID_BASE_URL,
        cookies={"ac_token": SECURITY.token},
    ) as http:
        responses = await asyncio.gather(
            http.post(url, content=raw, headers=headers),
            http.post(url, content=raw, headers=headers),
        )
    for response in responses:
        assert response.status_code == 200, response.text
    return [str(response.json()["status"]) for response in responses]


def test_concurrent_completes_ingest_the_segment_once(tmp_path: Path, agent_s3: Any) -> None:
    with hybrid_client(tmp_path, agent_s3) as client:
        ctx = _produce(client, tmp_path, _leased(client, tmp_path))
        _upload(agent_s3, ctx)
        statuses = call(client, _complete_concurrently, client, ctx)
        # Um conclui de verdade; o outro vê o job `succeeded` sob a trava e não faz nada.
        assert sorted(statuses) == ["already_completed", "completed"]
        assert call(client, _counts, app_state(client).session_factory) == (1, 1)
        state = call(client, _job_state, app_state(client).session_factory, ctx["job_id"])
        assert state["status"] == "succeeded"

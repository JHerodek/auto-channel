"""Callback assinado do Lambda: `POST /api/v1/render/callback` (F6-T03b, passo 4)."""

import json
import time
import uuid
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import func, select

from autochannel.agent.signing import sign
from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.render_segment import RenderSegment
from autochannel.db.models.usage_record import UsageRecord
from tests.integration.agent.support import (
    AGENT_BUCKET,
    FRAMES,
    app_state,
    call,
    render_video,
    seed,
)
from tests.integration.render.lambda_support import (
    CALLBACK_PATH,
    FakeLambdaClient,
    lambda_client,
    make_backend,
    sha256_hex,
    signed_headers,
)


def _post(
    client: Any, body: dict[str, Any], *, ts: int | None = None, key: str | None = None
) -> Any:
    raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    headers = signed_headers(body["job_id"], raw, ts=ts)
    if key is not None:
        headers["X-AC-Signature"] = sign(
            key.encode(), ts=int(headers["X-AC-Timestamp"]), job_id=body["job_id"], body=raw
        )
    return client.post(CALLBACK_PATH, content=raw, headers=headers)


def _dispatch(client: Any, tmp_path: Path, s3: Any, fake: FakeLambdaClient) -> dict[str, Any]:
    """Semeia um segmento, despacha ao Lambda falso e devolve o que o Lambda receberia."""
    backend = make_backend(client, fake, tmp_path, s3)
    project_id, job_id = seed(client, tmp_path, caption=None)
    assert call(client, backend.dispatch_once, utcnow()) is True
    event = fake.event()
    return {
        "project_id": project_id,
        "job_id": str(job_id),
        "output_key": event["output"]["key"],
        "backend": backend,
    }


def _render_and_upload(client: Any, tmp_path: Path, s3: Any, output_key: str) -> dict[str, Any]:
    """Faz o que o Lambda faria: render real de 47 quadros e envio para a chave de saída."""
    out = tmp_path / "lambda-out.mp4"
    call(client, render_video, out, FRAMES)
    data = out.read_bytes()
    s3.put_object(Bucket=AGENT_BUCKET, Key=output_key, Body=data)
    return {"frame_count": FRAMES, "sha256": sha256_hex(data), "size_bytes": len(data)}


def _ok_body(
    job_id: str, output_key: str, result: dict[str, Any], duration_ms: int = 12_000
) -> dict[str, Any]:
    return {
        "job_id": job_id,
        "status": "ok",
        "output_key": output_key,
        "duration_ms": duration_ms,
        **result,
    }


def _job(client: Any, job_id: str) -> dict[str, Any]:
    async def read(jid: str) -> dict[str, Any]:
        async with app_state(client).session_factory() as session:
            job = await session.get(Job, uuid.UUID(jid))
            assert job is not None
            snap = {
                "status": job.status,
                "attempts": job.attempts,
                "payload": dict(job.payload or {}),
            }
            await session.commit()
            return snap

    result: dict[str, Any] = call(client, read, job_id)
    return result


def _lambda_gb_s(client: Any) -> list[Decimal]:
    async def read() -> list[Decimal]:
        async with app_state(client).session_factory() as session:
            rows = (
                await session.execute(
                    select(UsageRecord.quantity).where(
                        UsageRecord.provider == "lambda", UsageRecord.metric == "lambda_gb_s"
                    )
                )
            ).scalars()
            values = [Decimal(str(v)) for v in rows]
            await session.commit()
            return values

    result: list[Decimal] = call(client, read)
    return result


def _segments(client: Any) -> int:
    async def read() -> int:
        async with app_state(client).session_factory() as session:
            count = await session.scalar(select(func.count()).select_from(RenderSegment))
            await session.commit()
            return int(count or 0)

    result: int = call(client, read)
    return result


def test_bad_signature_is_401_and_the_job_stays_leased(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        ctx = _dispatch(client, tmp_path, agent_s3, fake)
        result = _render_and_upload(client, tmp_path, agent_s3, ctx["output_key"])
        body = _ok_body(ctx["job_id"], ctx["output_key"], result)
        raw = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
        headers = signed_headers(ctx["job_id"], raw)
        headers["X-AC-Signature"] = "0" * 64
        response = client.post(CALLBACK_PATH, content=raw, headers=headers)
        assert response.status_code == 401
        assert response.json()["code"] == "render.bad_signature"
        assert _job(client, ctx["job_id"])["status"] == "leased"
        assert _lambda_gb_s(client) == []


def test_wrong_key_and_stale_timestamp_are_401(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        ctx = _dispatch(client, tmp_path, agent_s3, fake)
        result = _render_and_upload(client, tmp_path, agent_s3, ctx["output_key"])
        body = _ok_body(ctx["job_id"], ctx["output_key"], result)
        wrong = _post(client, body, key="test-other-key-0000")
        assert wrong.status_code == 401
        stale = _post(client, body, ts=int(time.time()) - 600)
        assert stale.status_code == 401
        assert _job(client, ctx["job_id"])["status"] == "leased"


def test_ok_concludes_and_records_36_gb_s(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        ctx = _dispatch(client, tmp_path, agent_s3, fake)
        result = _render_and_upload(client, tmp_path, agent_s3, ctx["output_key"])
        response = _post(client, _ok_body(ctx["job_id"], ctx["output_key"], result))
        assert response.status_code == 200, response.text
        assert response.json() == {"status": "completed"}
        assert _job(client, ctx["job_id"])["status"] == "succeeded"
        assert _lambda_gb_s(client) == [Decimal("36.0000")]  # 3072 MB x 12 s
        assert _segments(client) == 1
        remaining = agent_s3.list_objects_v2(Bucket=AGENT_BUCKET, Prefix="render/")
        assert "Contents" not in remaining


def test_duplicate_ok_is_idempotent(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        ctx = _dispatch(client, tmp_path, agent_s3, fake)
        result = _render_and_upload(client, tmp_path, agent_s3, ctx["output_key"])
        body = _ok_body(ctx["job_id"], ctx["output_key"], result)
        assert _post(client, body).status_code == 200
        again = _post(client, body)
        assert again.status_code == 200
        assert again.json() == {"status": "already_completed"}
        assert _lambda_gb_s(client) == [Decimal("36.0000")]
        assert _segments(client) == 1


def test_error_returns_the_job_to_the_queue(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        ctx = _dispatch(client, tmp_path, agent_s3, fake)
        body = {
            "job_id": ctx["job_id"],
            "status": "error",
            "duration_ms": 12_000,
            "code": "render.frame_mismatch",
            "message": "esperado 47, saiu 46",
        }
        response = _post(client, body)
        assert response.status_code == 200
        assert response.json() == {"status": "queued"}
        snap = _job(client, ctx["job_id"])
        assert snap["status"] == "queued"
        assert snap["attempts"] == 1


def test_second_failure_hands_the_segment_to_inline(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        ctx = _dispatch(client, tmp_path, agent_s3, fake)
        error = {
            "job_id": ctx["job_id"],
            "status": "error",
            "duration_ms": 0,
            "code": "render.frame_mismatch",
            "message": "x",
        }
        assert _post(client, error).json() == {"status": "queued"}
        # a segunda tentativa: o despacho roda com `now` depois do run_after do atraso
        call(client, ctx["backend"].dispatch_once, utcnow() + timedelta(hours=1))
        assert _job(client, ctx["job_id"])["attempts"] == 2
        response = _post(client, {**error, "message": "y"})
        assert response.json() == {"status": "fallback"}
        snap = _job(client, ctx["job_id"])
        assert snap["status"] == "queued"
        assert snap["payload"]["excluded_backends"] == ["lambda"]

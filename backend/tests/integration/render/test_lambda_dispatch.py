"""Despacho assíncrono ao Lambda com cliente falso (F6-T03b, passo 3)."""

import uuid
from datetime import UTC
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select
from tests.integration.agent.support import app_state, call, seed
from tests.integration.render.lambda_support import (
    FakeLambdaClient,
    lambda_client,
    make_backend,
)

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.job_event import JobEvent
from autochannel.pipeline.render_segments import CachedSegment
from autochannel.render.backends import lambda_backend
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService
from autochannel.usage.service import record_usage


async def _snapshot(factory: Any, job_id: uuid.UUID) -> dict[str, Any]:
    """Campos do job lidos dentro da sessão (depois do fechamento os atributos já expiraram)."""
    async with factory() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        run_after = job.run_after
        if run_after is not None and run_after.tzinfo is None:
            run_after = run_after.replace(tzinfo=UTC)
        snap = {
            "status": job.status,
            "attempts": job.attempts,
            "run_after": run_after,
            "payload": dict(job.payload or {}),
            "result": job.result,
            "error": job.error,
        }
        await session.commit()
        return snap


def _state(client: Any, job_id: uuid.UUID) -> dict[str, Any]:
    result: dict[str, Any] = call(client, _snapshot, app_state(client).session_factory, job_id)
    return result


async def _events_text(factory: Any, job_id: uuid.UUID) -> str:
    async with factory() as session:
        rows = (await session.execute(select(JobEvent).where(JobEvent.job_id == job_id))).scalars()
        parts = [f"{row.message} {row.data}" for row in rows]
        await session.commit()
    return " ".join(parts)


def test_five_segments_go_out_and_the_sixth_waits(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        backend = make_backend(client, fake, tmp_path, agent_s3)
        job_ids = [seed(client, tmp_path, caption=None)[1] for _ in range(6)]
        results = [call(client, backend.dispatch_once, utcnow()) for _ in range(6)]
        assert results == [True, True, True, True, True, False]
        assert len(fake.calls) == 5
        statuses = [_state(client, job_id)["status"] for job_id in job_ids]
        assert statuses == ["leased"] * 5 + ["queued"]


def test_invoke_error_returns_the_job_to_the_queue_with_a_delay(
    tmp_path: Path, agent_s3: Any
) -> None:
    fake = FakeLambdaClient(status=500)
    with lambda_client(tmp_path, agent_s3) as client:
        backend = make_backend(client, fake, tmp_path, agent_s3)
        job_id = seed(client, tmp_path, caption=None)[1]
        assert call(client, backend.dispatch_once, utcnow()) is True
        snap = _state(client, job_id)
        assert snap["status"] == "queued"
        assert snap["attempts"] == 1
        assert snap["run_after"] > utcnow()


def test_cached_segment_is_resolved_without_invoking_lambda(
    tmp_path: Path, agent_s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def cached(ctx: Any, payload: dict[str, Any]) -> CachedSegment:
        return CachedSegment(digest="c" * 64)

    monkeypatch.setattr(lambda_backend, "prepare_segment", cached)
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        backend = make_backend(client, fake, tmp_path, agent_s3)
        job_id = seed(client, tmp_path, caption=None)[1]
        assert call(client, backend.dispatch_once, utcnow()) is True
        assert fake.calls == []
        assert _state(client, job_id)["status"] == "succeeded"


def test_no_aws_credential_reaches_job_events_or_rows(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        backend = make_backend(client, fake, tmp_path, agent_s3)
        job_id = seed(client, tmp_path, caption=None)[1]
        call(client, backend.dispatch_once, utcnow())
        factory = app_state(client).session_factory
        text = call(client, _events_text, factory, job_id)
        assert "dispatched_lambda" in text
        snap = _state(client, job_id)
        blob = f"{text} {snap['payload']} {snap['result']} {snap['error']}".lower()
        assert "akia" not in blob
        assert "aws_secret" not in blob
        assert "secret" not in blob


def test_spent_cap_means_no_dispatch_at_all(tmp_path: Path, agent_s3: Any) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        backend = make_backend(client, fake, tmp_path, agent_s3)
        project_id, job_id = seed(client, tmp_path, caption=None)

        async def spend_and_cap() -> None:
            async with app_state(client).session_factory() as session:
                await SettingsService(session).put_layer(
                    Scope.GLOBAL, None, "render", {"lambda_monthly_gb_s": 1.0}
                )
                await record_usage(
                    session,
                    project_id=project_id,
                    provider="lambda",
                    metric="lambda_gb_s",
                    quantity=Decimal("2"),
                    cost_usd=Decimal("0"),
                    job_id=None,
                    occurred_on=utcnow().date(),
                )
                await session.commit()

        call(client, spend_and_cap)
        assert call(client, backend.dispatch_once, utcnow()) is False
        assert fake.calls == []
        assert _state(client, job_id)["status"] == "queued"


def test_segment_over_the_cap_goes_back_to_inline_without_an_attempt(
    tmp_path: Path, agent_s3: Any
) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        backend = make_backend(client, fake, tmp_path, agent_s3)
        job_id = seed(client, tmp_path, caption=None)[1]

        async def cap_low() -> None:
            async with app_state(client).session_factory() as session:
                await SettingsService(session).put_layer(
                    Scope.GLOBAL, None, "render", {"lambda_monthly_gb_s": 1.0}
                )
                await session.commit()

        call(client, cap_low)
        assert call(client, backend.dispatch_once, utcnow()) is True
        assert fake.calls == []
        snap = _state(client, job_id)
        assert snap["status"] == "queued"
        assert snap["attempts"] == 0
        assert snap["payload"]["excluded_backends"] == ["lambda"]

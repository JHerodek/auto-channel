"""Fallback do Lambda para o inline (F6-T03b, passo 5): teto estourado ou falhas repetidas."""

from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from tests.integration.agent.support import app_state, call, seed
from tests.integration.render.lambda_support import FakeLambdaClient, lambda_client, make_backend

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.usage_record import UsageRecord
from autochannel.jobs.types import JobStatus
from autochannel.jobs.worker import Worker
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService

SEGMENT = frozenset({"render.segment"})


def _inline_worker(client: Any) -> Worker:
    """Worker inline: não pega `render.segment` (é do Lambda), exceto o que o Lambda recusou."""

    async def excluded() -> frozenset[str]:
        return SEGMENT

    return Worker(
        app_state(client).session_factory,
        worker_id="inline:main",
        excluded_types=excluded,
        fallback_types=SEGMENT,
        fallback_from="lambda",
    )


async def _lambda_usage(factory: Any) -> int:
    async with factory() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(UsageRecord)
            .where(UsageRecord.provider == "lambda", UsageRecord.metric == "lambda_gb_s")
        )
        await session.commit()
        return int(count or 0)


async def _set_cap(factory: Any, cap: float) -> None:
    async with factory() as session:
        await SettingsService(session).put_layer(
            Scope.GLOBAL, None, "render", {"lambda_monthly_gb_s": cap}
        )
        await session.commit()


async def _worker_id(factory: Any, job_id: Any) -> tuple[str | None, str]:
    async with factory() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        result = (job.worker_id, job.status)
        await session.commit()
        return result


def test_job_over_the_cap_runs_inline_and_the_month_usage_does_not_grow(
    tmp_path: Path, agent_s3: Any
) -> None:
    fake = FakeLambdaClient()
    with lambda_client(tmp_path, agent_s3) as client:
        factory = app_state(client).session_factory
        backend = make_backend(client, fake, tmp_path, agent_s3)
        _, job_id = seed(client, tmp_path, caption=None)
        call(client, _set_cap, factory, 1.0)  # 47 quadros estimam ~19 GB-s: não cabe em 1 GB-s

        assert call(client, backend.dispatch_once, utcnow()) is True
        assert fake.calls == []
        assert call(client, _lambda_usage, factory) == 0

        worker = _inline_worker(client)
        reserved = call(client, worker._reserve_one)
        assert reserved is not None
        assert reserved.id == job_id
        assert reserved.worker_id == "inline:main"
        assert call(client, _lambda_usage, factory) == 0


def test_inline_worker_leaves_segments_alone_when_lambda_did_not_refuse_them(
    tmp_path: Path, agent_s3: Any
) -> None:
    with lambda_client(tmp_path, agent_s3) as client:
        factory = app_state(client).session_factory
        _, job_id = seed(client, tmp_path, caption=None)
        worker = _inline_worker(client)
        assert call(client, worker._reserve_one) is None
        worker_id, status = call(client, _worker_id, factory, job_id)
        assert status == JobStatus.QUEUED.value
        assert worker_id != "inline:main"

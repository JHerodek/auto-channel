"""Despacho ao Lambda com cliente FALSO (F6-T03b). Nenhuma chamada à AWS."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import boto3
import pytest
from botocore.config import Config
from moto import mock_aws
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models.job import Job
from autochannel.db.repositories import projects
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability, JobStatus
from autochannel.pipeline.render_segments import SegmentPlan
from autochannel.render.backends import lambda_backend as lb
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec
from autochannel.storage.s3 import S3Storage

BUCKET = "auto-channel-dispatch-test"
NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)


class FakeLambdaClient:
    def __init__(self, status: int = 202) -> None:
        self.calls: list[dict[str, Any]] = []
        self.status = status

    def invoke(self, **kwargs: Any) -> dict[str, Any]:
        self.calls.append(kwargs)
        return {"StatusCode": self.status}


def _plan(project_id: uuid.UUID, clip: Path, digest: str = "digest-1") -> SegmentPlan:
    spec = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=clip,
        in_s=0.0,
        motion="fit",
        frame_count=90,
        fps=30,
        clip_duration_s=5.0,
    )
    return SegmentPlan(
        render_id=uuid.uuid4(),
        project_id=project_id,
        scene_id=uuid.uuid4(),
        position=0,
        frame_count=90,
        spec=spec,
        profile=RenderProfile(width=1280, height=720, fps=30),
        vertical_mode=None,
        digest=digest,
        clip_path=clip,
        ass_text=None,
    )


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


@pytest.fixture
def store() -> Iterator[S3Storage]:
    with mock_aws():
        client = boto3.client(
            "s3", region_name="us-east-1", config=Config(signature_version="s3v4")
        )
        client.create_bucket(Bucket=BUCKET)
        yield S3Storage(BUCKET, client=client)


@pytest.fixture
def settings() -> lb.LambdaSettings:
    return lb.LambdaSettings(
        function_name="auto-channel-render",
        callback_url="https://painel.test/api/v1/render/callback",
    )


async def _project_and_jobs(factory: async_sessionmaker, count: int) -> uuid.UUID:
    async with factory() as session:
        project = await projects.create(
            session, {"name": "Canal", "slug": f"canal-{uuid.uuid4().hex[:6]}"}
        )
        for _ in range(count):
            await enqueue(session, "render.segment", {"scene": 1}, now=NOW,
                          project_id=project.id, required_capability=Capability.FFMPEG)  # fmt: skip
        await session.commit()
        return project.id


async def test_dispatch_sends_one_event_without_credentials(
    factory: async_sessionmaker,
    store: S3Storage,
    settings: lb.LambdaSettings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    project_id = await _project_and_jobs(factory, 1)
    clip = tmp_path / "clip.mp4"
    clip.write_bytes(b"clip")
    monkeypatch.setattr(lb, "prepare_segment", _fake_prepare(project_id, tmp_path / "clip.mp4"))
    fake = FakeLambdaClient()
    handled = await lb.dispatch_once(
        factory, client=fake, transfer=store, storage_root=tmp_path, settings=settings, now=NOW
    )
    assert handled is True
    assert len(fake.calls) == 1
    payload = fake.calls[0]["Payload"].decode()
    assert "AKIA" not in payload
    assert "aws_secret" not in payload
    assert "X-Amz-Signature" in payload


def _fake_prepare(project_id: uuid.UUID, clip: Path) -> Any:
    async def _prepare(ctx: Any, payload: dict[str, Any]) -> Any:
        return _plan(project_id, clip)

    return _prepare


async def test_concurrency_limit_stops_the_sixth_dispatch(
    factory: async_sessionmaker,
    store: S3Storage,
    settings: lb.LambdaSettings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    project_id = await _project_and_jobs(factory, 6)
    (tmp_path / "clip.mp4").write_bytes(b"clip")
    monkeypatch.setattr(lb, "prepare_segment", _fake_prepare(project_id, tmp_path / "clip.mp4"))
    fake = FakeLambdaClient()
    results = [
        await lb.dispatch_once(
            factory, client=fake, transfer=store, storage_root=tmp_path, settings=settings, now=NOW
        )
        for _ in range(6)
    ]
    assert results == [True, True, True, True, True, False]
    assert len(fake.calls) == 5


async def test_invoke_failure_requeues_with_retry(
    factory: async_sessionmaker,
    store: S3Storage,
    settings: lb.LambdaSettings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    project_id = await _project_and_jobs(factory, 1)
    (tmp_path / "clip.mp4").write_bytes(b"clip")
    monkeypatch.setattr(lb, "prepare_segment", _fake_prepare(project_id, tmp_path / "clip.mp4"))
    await lb.dispatch_once(
        factory,
        client=FakeLambdaClient(status=500),
        transfer=store,
        storage_root=tmp_path,
        settings=settings,
        now=NOW,
    )
    async with factory() as session:
        job = (await session.execute(select(Job))).scalar_one()
    assert job.status == JobStatus.QUEUED.value

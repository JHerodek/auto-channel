import asyncio
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.engine import create_engine
from autochannel.db.models.project import Project
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability
from tests.conftest import LOCAL_BASE_URL, migrated_db_url

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
def jobs_client(
    tmp_path: Path, local_security: SecuritySettings
) -> Iterator[tuple[TestClient, str]]:
    url = migrated_db_url(tmp_path)
    app = create_app(local_security, engine=create_engine(url), run_worker=False)
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        yield client, url


async def _enqueue_three(url: str) -> None:
    engine = create_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            await enqueue(session, "test.echo", {"i": 1}, now=NOW)
            await enqueue(
                session,
                "test.echo",
                {"i": 2},
                now=NOW,
                required_capability=Capability.FFMPEG,
            )
            await enqueue(session, "test.echo", {"i": 3}, now=NOW)
            await session.commit()
    finally:
        await engine.dispose()


def _set_lease_owner(url: str, owner: str) -> None:
    db_file = url.removeprefix("sqlite+aiosqlite:///")
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "UPDATE jobs SET lease_owner = ? WHERE id = (SELECT id FROM jobs LIMIT 1)",
            (owner,),
        )


def test_list_filters_by_status_and_capability(jobs_client: tuple[TestClient, str]) -> None:
    client, url = jobs_client
    asyncio.run(_enqueue_three(url))

    queued = client.get("/api/v1/jobs", params={"status": "queued"}).json()
    ffmpeg = client.get("/api/v1/jobs", params={"capability": "ffmpeg"}).json()

    assert len(queued["items"]) == 3
    assert len(ffmpeg["items"]) == 1
    assert ffmpeg["items"][0]["required_capability"] == "ffmpeg"


def test_backend_is_derived_from_lease_owner(jobs_client: tuple[TestClient, str]) -> None:
    client, url = jobs_client
    asyncio.run(_enqueue_three(url))
    _set_lease_owner(url, "agent:maquina-1")

    agents = client.get("/api/v1/jobs", params={"backend": "agent"}).json()
    items: list[dict[str, Any]] = client.get("/api/v1/jobs").json()["items"]

    assert len(agents["items"]) == 1
    assert sorted(item["backend"] or "-" for item in items) == ["-", "-", "agent"]


def test_list_paginates_newest_first_without_repeats(jobs_client: tuple[TestClient, str]) -> None:
    client, url = jobs_client
    asyncio.run(_enqueue_three(url))

    seen: list[str] = []
    cursor: str | None = None
    while True:
        params: dict[str, str] = {"limit": "2"} | ({"cursor": cursor} if cursor else {})
        body = client.get("/api/v1/jobs", params=params).json()
        seen += [item["id"] for item in body["items"]]
        cursor = body["next_cursor"]
        if cursor is None:
            break

    assert len(seen) == 3
    assert len(set(seen)) == 3


def test_rate_buckets_list_is_empty_before_any_limit_is_used(
    jobs_client: tuple[TestClient, str],
) -> None:
    client, _ = jobs_client

    assert client.get("/api/v1/rate-buckets").json() == []


def test_rate_buckets_show_limits_and_current_usage(jobs_client: tuple[TestClient, str]) -> None:
    client, url = jobs_client
    asyncio.run(_use_a_bucket(url))

    (bucket,) = client.get("/api/v1/rate-buckets").json()

    assert bucket["rate_key"] == "gemini:flash"
    assert bucket["limits"]["rpm"] == 15
    assert bucket["day_limit"] == 1500
    assert bucket["day_used"] == 1
    assert 13.9 < bucket["tokens_available"] <= 15


async def _use_a_bucket(url: str) -> None:
    from autochannel.jobs.ratelimit import Limits, RateLimiter

    engine = create_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            decision = await RateLimiter().acquire(
                session, "gemini:flash", Limits(rpm=15, rpd=1500), now=datetime.now(UTC)
            )
            assert decision.allowed
            await session.commit()
    finally:
        await engine.dispose()


def test_backend_filter_still_finds_jobs_that_already_finished(
    jobs_client: tuple[TestClient, str],
) -> None:
    """`lease_owner` é zerado ao concluir; `worker_id` guarda quem executou."""
    client, url = jobs_client
    asyncio.run(_enqueue_three(url))
    db_file = url.removeprefix("sqlite+aiosqlite:///")
    with sqlite3.connect(db_file) as conn:
        conn.execute(
            "UPDATE jobs SET status = 'succeeded', lease_owner = NULL, worker_id = 'agent:m1' "
            "WHERE id = (SELECT id FROM jobs LIMIT 1)"
        )

    done = client.get("/api/v1/jobs", params={"backend": "agent"}).json()["items"]

    assert len(done) == 1
    assert done[0]["status"] == "succeeded"
    assert done[0]["backend"] == "agent"


async def _enqueue_for_production(url: str) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Falha antiga da produção alvo, 105 jobs mais novos de outra, 1 igual em outro projeto."""
    target, other = uuid.uuid4(), uuid.uuid4()
    project_a, project_b = uuid.uuid4(), uuid.uuid4()
    engine = create_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            for pid, slug in ((project_a, "a"), (project_b, "b")):
                session.add(Project(id=pid, name=slug, slug=slug))
            await session.flush()
            old = await enqueue(
                session,
                "seo.generate",
                {"production_id": str(target)},
                now=NOW,
                project_id=project_a,
            )
            old.status = "failed"
            for i in range(105):
                await enqueue(
                    session,
                    "seo.generate",
                    {"production_id": str(other)},
                    now=NOW + timedelta(minutes=i + 1),
                    project_id=project_a,
                )
            await enqueue(
                session,
                "seo.generate",
                {"production_id": str(target)},
                now=NOW + timedelta(hours=5),
                project_id=project_b,
            )
            await session.commit()
    finally:
        await engine.dispose()
    return target, project_a, project_b


def test_production_filter_finds_job_buried_under_other_productions(
    jobs_client: tuple[TestClient, str],
) -> None:
    client, url = jobs_client
    target, project_a, project_b = asyncio.run(_enqueue_for_production(url))

    body = client.get(
        "/api/v1/jobs",
        params={
            "type": "seo.generate",
            "project_id": str(project_a),
            "production_id": str(target),
            "limit": 1,
        },
    ).json()
    in_b = client.get(
        "/api/v1/jobs",
        params={"project_id": str(project_b), "production_id": str(target), "limit": 1},
    ).json()
    unknown = client.get("/api/v1/jobs", params={"production_id": str(uuid.uuid4())}).json()

    assert [(j["status"], j["production_id"]) for j in body["items"]] == [("failed", str(target))]
    assert [j["status"] for j in in_b["items"]] == ["queued"]
    assert unknown["items"] == []

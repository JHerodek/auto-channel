"""Heartbeat, cancelamento e exclusão do inline com agente online (F6-T01a, passo 5)."""

import uuid
from pathlib import Path
from typing import Any, cast

import pytest
from anyio.from_thread import BlockingPortal
from fastapi import FastAPI
from fastapi.testclient import TestClient

from autochannel.agent.presence import excluded_while_agent_online
from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import Settings
from autochannel.db.base import utcnow
from autochannel.db.engine import create_engine
from autochannel.db.models.job import Job
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL, migrated_db_url

TEST_KEK = StaticKekProvider(b"k" * 32)


def _portal(client: TestClient) -> BlockingPortal:
    assert client.portal is not None
    return client.portal


SECURITY = build_security_settings(8000, deploy_profile="hybrid")


@pytest.fixture
def client(tmp_path: Path) -> Any:
    url = migrated_db_url(tmp_path)
    settings = Settings(
        deploy_profile="hybrid", database_url=url, run_worker=False, s3_bucket="autochannel-test"
    )
    app = create_app(
        SECURITY,
        kek_provider=TEST_KEK,
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )
    test_client = TestClient(app, base_url=LOCAL_BASE_URL)
    test_client.cookies.set("ac_token", SECURITY.token)
    with test_client:
        cast(FastAPI, test_client.app).state.lease_timeout_s = 0.3
        yield test_client


def _agent(client: TestClient, name: str) -> str:
    response = client.post(
        "/api/v1/agents", json={"name": name, "capabilities": ["ffmpeg"], "slots": 1}
    )
    token: str = response.json()["token"]
    return token


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _enqueue_and_lease(client: TestClient, token: str) -> str:
    factory = cast(FastAPI, client.app).state.session_factory

    async def go() -> str:
        async with factory() as session:
            job = await enqueue(
                session, "render.segment", {}, now=utcnow(), required_capability=Capability.FFMPEG
            )
            await session.commit()
            return str(job.id)

    job_id: str = _portal(client).call(go)
    lease = client.post(
        "/api/v1/agents/lease",
        json={"capabilities": ["ffmpeg"], "slots_free": 1},
        headers=_bearer(token),
    )
    assert lease.status_code == 200, lease.text
    return job_id


def test_heartbeat_reports_progress_and_keeps_lease(client: TestClient) -> None:
    token = _agent(client, "pc-da-sala")
    job_id = _enqueue_and_lease(client, token)
    response = client.post(
        f"/api/v1/agents/jobs/{job_id}/heartbeat",
        json={"progress": 0.4, "message": "frame 120/300"},
        headers=_bearer(token),
    )
    assert response.status_code == 200, response.text
    assert response.json() == {"cancel": False}
    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job["progress"] == pytest.approx(0.4)
    assert job["progress_message"] == "frame 120/300"


def test_heartbeat_from_another_agent_is_409(client: TestClient) -> None:
    token_a = _agent(client, "pc-a")
    token_b = _agent(client, "pc-b")
    job_id = _enqueue_and_lease(client, token_a)
    response = client.post(
        f"/api/v1/agents/jobs/{job_id}/heartbeat",
        json={"progress": 0.1},
        headers=_bearer(token_b),
    )
    assert response.status_code == 409
    assert response.json()["code"] == "jobs.lease_lost"


def test_heartbeat_reports_cancellation(client: TestClient) -> None:
    token = _agent(client, "pc-da-sala")
    job_id = _enqueue_and_lease(client, token)
    factory = cast(FastAPI, client.app).state.session_factory

    async def cancel() -> None:
        async with factory() as session:
            job = await session.get(Job, uuid.UUID(job_id))
            assert job is not None
            job.status = "cancelled"
            await session.commit()

    _portal(client).call(cancel)
    response = client.post(
        f"/api/v1/agents/jobs/{job_id}/heartbeat",
        json={"progress": 0.5},
        headers=_bearer(token),
    )
    assert response.status_code == 200
    assert response.json() == {"cancel": True}


def test_inline_excludes_segments_only_while_agent_is_online(client: TestClient) -> None:
    factory = cast(FastAPI, client.app).state.session_factory

    def excluded() -> frozenset[str]:
        result: frozenset[str] = _portal(client).call(excluded_while_agent_online, factory)
        return result

    assert excluded() == frozenset()
    token = _agent(client, "pc-da-sala")
    _enqueue_and_lease(client, token)  # o lease marca o agente como visto agora
    assert excluded() == frozenset({"render.segment"})

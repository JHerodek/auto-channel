"""Lease por long-poll dos agentes de render (F6-T01a, passo 4)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any, cast

import pytest
from anyio.from_thread import BlockingPortal
from fastapi import FastAPI
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import Settings
from autochannel.db.base import utcnow
from autochannel.db.engine import create_engine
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
def client(tmp_path: Path) -> Iterator[TestClient]:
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


def _agent(client: TestClient, name: str = "pc-da-sala") -> str:
    response = client.post(
        "/api/v1/agents", json={"name": name, "capabilities": ["ffmpeg"], "slots": 1}
    )
    assert response.status_code == 201, response.text
    token: str = response.json()["token"]
    return token


def _enqueue(client: TestClient, job_type: str, capability: Capability) -> str:
    factory = cast(FastAPI, client.app).state.session_factory

    async def go() -> str:
        async with factory() as session:
            job = await enqueue(
                session,
                job_type,
                {"scene": 1},
                now=utcnow(),
                required_capability=capability,
            )
            await session.commit()
            return str(job.id)

    job_id: str = _portal(client).call(go)
    return job_id


def _lease(client: TestClient, token: str, slots_free: int = 1) -> Any:
    return client.post(
        "/api/v1/agents/lease",
        json={"capabilities": ["ffmpeg"], "slots_free": slots_free, "os": "win32"},
        headers={"Authorization": f"Bearer {token}"},
    )


def test_empty_queue_returns_204_after_timeout(client: TestClient) -> None:
    token = _agent(client)
    assert _lease(client, token).status_code == 204


def test_segment_is_leased_and_owned_by_agent(client: TestClient) -> None:
    token = _agent(client)
    job_id = _enqueue(client, "render.segment", Capability.FFMPEG)
    response = _lease(client, token)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["job_id"] == job_id
    assert body["type"] == "render.segment"
    assert body["heartbeat_every_s"] == 15
    job = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job["backend"] == "agent"


def test_io_job_is_never_leased_to_agent(client: TestClient) -> None:
    token = _agent(client)
    _enqueue(client, "render.segment", Capability.IO)
    assert _lease(client, token).status_code == 204


def test_other_types_are_not_leased(client: TestClient) -> None:
    token = _agent(client)
    _enqueue(client, "render.assemble", Capability.FFMPEG)
    assert _lease(client, token).status_code == 204


def test_two_agents_one_job_only_one_receives_it(client: TestClient) -> None:
    token_a = _agent(client, "pc-a")
    token_b = _agent(client, "pc-b")
    _enqueue(client, "render.segment", Capability.FFMPEG)
    statuses = sorted([_lease(client, token_a).status_code, _lease(client, token_b).status_code])
    assert statuses == [200, 204]


def test_no_free_slot_returns_204_without_waiting(client: TestClient) -> None:
    token = _agent(client)
    _enqueue(client, "render.segment", Capability.FFMPEG)
    assert _lease(client, token, slots_free=0).status_code == 204


def test_revoked_agent_cannot_lease(client: TestClient) -> None:
    token = _agent(client)
    listing = client.get("/api/v1/agents").json()
    client.post(f"/api/v1/agents/{listing[0]['id']}/actions/revoke")
    response = _lease(client, token)
    assert response.status_code == 401
    assert response.json()["code"] == "agent.revoked"


def test_lease_without_token_is_401(client: TestClient) -> None:
    response = client.post("/api/v1/agents/lease", json={"slots_free": 1})
    assert response.status_code == 401
    assert response.json()["code"] == "agent.invalid_token"


def test_lease_is_404_outside_hybrid(tmp_path: Path) -> None:
    url = migrated_db_url(tmp_path)
    settings = Settings(deploy_profile="dev", database_url=url, run_worker=False)
    security = build_security_settings(8000, deploy_profile="dev")
    app = create_app(
        security,
        kek_provider=TEST_KEK,
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", security.token)
    response = client.post(
        "/api/v1/agents/lease",
        json={"slots_free": 1},
        headers={"Authorization": "Bearer acag_qualquer"},
    )
    assert response.status_code == 404
    assert response.json()["code"] == "agents.disabled"

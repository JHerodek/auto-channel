"""API do Render Agent (F6-T01a): auth, perfil, lease por long-poll e heartbeat."""

import asyncio
import uuid
from collections.abc import Callable, Coroutine, Iterator
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from autochannel.api.agents import lease as lease_api
from autochannel.api.agents.deps import LeaseSettings, get_lease_settings
from autochannel.api.agents.remote_io import RemoteIo
from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import Settings
from autochannel.db.engine import create_engine
from autochannel.db.models.job import Job
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability, JobStatus
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL, migrated_db_url

NOW = datetime(2026, 11, 26, 12, 0, tzinfo=UTC)
FAST_WAIT = LeaseSettings(wait_s=0.3, poll_s=0.05)


BUCKET = "auto-channel-agents-test"
CALLBACK_SECRET = "test-secret-0000"  # noqa: S105 - segredo de teste inventado
SETUP_TOKEN = "setup-token-0000"  # noqa: S105 - segredo de teste inventado


async def fake_prepare(ctx: Any, payload: dict[str, Any]) -> SimpleNamespace:
    """Plano falso: o render real (cena, FFmpeg, banco de renders) é coberto por outros testes."""
    return SimpleNamespace(
        digest="digest-1",
        frame_count=90,
        cached_asset_id=None,
        project_id=None,
        ass_text=None,
        clip_path=Path("clip.mp4"),
    )


async def fake_remote_io(transfer: Any, plan: Any, job_id: uuid.UUID) -> RemoteIo:
    return RemoteIo(
        args=["-y", "-i", "{input0}", "{output}"],
        inputs=[{"name": "input0", "url": "https://example.test/in0"}],
        output={"url": "https://example.test/out", "key": f"render/p/{job_id}/output.mp4"},
        expect={"frame_count": 90, "segment_hash": "digest-1"},
        keys=[],
    )


def _make_client(tmp_path: Path, profile: str) -> Iterator[TestClient]:
    url = migrated_db_url(tmp_path, f"agents-{profile}.db")
    security = build_security_settings(8000, deploy_profile=profile)
    settings = Settings(
        _env_file=None,
        deploy_profile=profile,
        database_url=url,
        s3_bucket=BUCKET,
        lambda_callback_secret=CALLBACK_SECRET,
        AUTOCHANNEL_SETUP_TOKEN=SETUP_TOKEN,
        storage_root=str(tmp_path / "storage"),
    )
    with mock_aws(), pytest.MonkeyPatch.context() as patches:
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
        patches.setattr(lease_api, "prepare_segment", fake_prepare)
        patches.setattr(lease_api, "build_remote_io", fake_remote_io)
        app = create_app(
            security,
            engine=create_engine(url),
            kek_provider=StaticKekProvider(b"k" * 32),
            run_worker=False,
            settings=settings,
        )
        app.dependency_overrides[get_lease_settings] = lambda: FAST_WAIT
        base = (
            LOCAL_BASE_URL.replace("http://", "https://") if profile == "hybrid" else LOCAL_BASE_URL
        )
        with TestClient(app, base_url=base) as client:
            client.cookies.set("ac_token", security.token)
            if profile == "hybrid":  # login obrigatório: setup de uso único e entra (F6-T05)
                body = {"password": "senha-de-teste-123", "setup_token": SETUP_TOKEN}
                assert client.post("/api/v1/auth/setup", json=body).status_code == 204
                assert (
                    client.post(
                        "/api/v1/auth/login", json={"password": body["password"]}
                    ).status_code
                    == 204
                )
            yield client


@pytest.fixture
def hybrid_client(tmp_path: Path) -> Iterator[TestClient]:
    yield from _make_client(tmp_path, "hybrid")


@pytest.fixture
def dev_client(tmp_path: Path) -> Iterator[TestClient]:
    yield from _make_client(tmp_path, "dev")


def _db_url(client: TestClient) -> str:
    return str(client.app.state.engine.url)  # type: ignore[attr-defined]


def _run_db[T](client: TestClient, operation: Callable[[Any], Coroutine[Any, Any, T]]) -> T:
    """Executa uma operação de banco fora do loop do TestClient, no mesmo arquivo do app."""

    async def _go() -> T:
        engine = create_async_engine(_db_url(client))
        try:
            return await operation(async_sessionmaker(engine, expire_on_commit=False))
        finally:
            await engine.dispose()

    return asyncio.run(_go())


def _enqueue(
    client: TestClient, type_: str, capability: Capability, project_id: uuid.UUID | None = None
) -> uuid.UUID:
    async def _do(factory: Any) -> uuid.UUID:
        async with factory() as session:
            job = await enqueue(
                session,
                type_,
                {"scene": 1},
                now=NOW,
                required_capability=capability,
                project_id=project_id,
            )
            await session.commit()
            return job.id

    return _run_db(client, _do)


def _create_agent(client: TestClient, name: str = "pc-da-sala") -> dict[str, Any]:
    response = client.post("/api/v1/agents", json={"name": name, "capabilities": ["ffmpeg"]})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def _lease(client: TestClient, token: str, capabilities: list[str] | None = None) -> Any:
    return client.post(
        "/api/v1/agents/lease",
        json={"capabilities": capabilities or ["ffmpeg"], "slots_free": 1},
        headers={"Authorization": f"Bearer {token}"},
    )


# --- Autenticação ---------------------------------------------------------------------------


def test_token_is_returned_once_and_never_listed(hybrid_client: TestClient) -> None:
    created = _create_agent(hybrid_client)
    assert created["token"].startswith("acag_")
    listing = hybrid_client.get("/api/v1/agents")
    assert listing.status_code == 200
    body = listing.text
    assert "token" not in body
    assert "token_hash" not in body
    assert "signing_key" not in body


def test_wrong_token_is_401(hybrid_client: TestClient) -> None:
    _create_agent(hybrid_client)
    response = _lease(hybrid_client, "acag_" + "x" * 43)
    assert response.status_code == 401
    assert response.json()["code"] == "agent.invalid_token"


def test_revoked_agent_is_401(hybrid_client: TestClient) -> None:
    created = _create_agent(hybrid_client)
    revoke = hybrid_client.post(f"/api/v1/agents/{created['id']}/actions/revoke")
    assert revoke.status_code == 200
    assert revoke.json()["status"] == "revoked"
    response = _lease(hybrid_client, created["token"])
    assert response.status_code == 401
    assert response.json()["code"] == "agent.revoked"


def test_creating_agent_without_instance_token_is_401(hybrid_client: TestClient) -> None:
    hybrid_client.cookies.clear()
    response = hybrid_client.post("/api/v1/agents", json={"name": "x"})
    assert response.status_code == 401
    assert response.json()["code"] == "auth.session_required"  # hybrid: login, não token


def test_lease_path_is_whole_route_not_prefix(hybrid_client: TestClient) -> None:
    hybrid_client.cookies.clear()
    # Rota inexistente: 404 (não há rota 'leasex'); a isenção não vale por prefixo.
    assert response.status_code == 404
    assert response.json()["code"] == "auth.session_required"  # hybrid: login, não token


# --- Perfil ---------------------------------------------------------------------------------


def test_routes_are_404_outside_hybrid(dev_client: TestClient) -> None:
    response = dev_client.post(
        "/api/v1/agents/lease", json={"capabilities": ["ffmpeg"], "slots_free": 1}
    )
    assert response.status_code == 404
    assert response.json()["code"] == "agents.disabled"


# --- Lease ----------------------------------------------------------------------------------


def test_empty_queue_returns_204(hybrid_client: TestClient) -> None:
    token = _create_agent(hybrid_client)["token"]
    assert _lease(hybrid_client, token).status_code == 204


def test_segment_job_is_leased_to_agent(hybrid_client: TestClient) -> None:
    token = _create_agent(hybrid_client)["token"]
    job_id = _enqueue(hybrid_client, "render.segment", Capability.FFMPEG)
    response = _lease(hybrid_client, token)
    assert response.status_code == 200
    body = response.json()
    assert body["job_id"] == str(job_id)
    assert body["type"] == "render.segment"
    assert body["heartbeat_every_s"] == 15


def test_io_job_is_never_leased(hybrid_client: TestClient) -> None:
    token = _create_agent(hybrid_client)["token"]
    _enqueue(hybrid_client, "render.segment", Capability.IO)
    assert _lease(hybrid_client, token, ["ffmpeg", "io"]).status_code == 204


def test_assemble_job_is_never_leased_to_agent(hybrid_client: TestClient) -> None:
    token = _create_agent(hybrid_client)["token"]
    _enqueue(hybrid_client, "render.assemble", Capability.FFMPEG)
    assert _lease(hybrid_client, token).status_code == 204


def test_two_agents_compete_for_one_job(hybrid_client: TestClient) -> None:
    first = _create_agent(hybrid_client, "pc-a")["token"]
    second = _create_agent(hybrid_client, "pc-b")["token"]
    _enqueue(hybrid_client, "render.segment", Capability.FFMPEG)
    statuses = sorted(
        [_lease(hybrid_client, first).status_code, _lease(hybrid_client, second).status_code]
    )
    assert statuses == [200, 204]


def test_zero_free_slots_returns_204_immediately(hybrid_client: TestClient) -> None:
    token = _create_agent(hybrid_client)["token"]
    _enqueue(hybrid_client, "render.segment", Capability.FFMPEG)
    response = hybrid_client.post(
        "/api/v1/agents/lease",
        json={"capabilities": ["ffmpeg"], "slots_free": 0},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 204


# --- Heartbeat ------------------------------------------------------------------------------


def test_heartbeat_extends_lease_and_reports_no_cancel(hybrid_client: TestClient) -> None:
    token = _create_agent(hybrid_client)["token"]
    job_id = _enqueue(hybrid_client, "render.segment", Capability.FFMPEG)
    _lease(hybrid_client, token)
    response = hybrid_client.post(
        f"/api/v1/agents/jobs/{job_id}/heartbeat",
        json={"progress": 0.4, "message": "frame 120/300"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json() == {"cancel": False}


def test_heartbeat_from_other_agent_is_409(hybrid_client: TestClient) -> None:
    owner = _create_agent(hybrid_client, "pc-a")["token"]
    other = _create_agent(hybrid_client, "pc-b")["token"]
    job_id = _enqueue(hybrid_client, "render.segment", Capability.FFMPEG)
    _lease(hybrid_client, owner)
    response = hybrid_client.post(
        f"/api/v1/agents/jobs/{job_id}/heartbeat",
        json={"progress": 0.1},
        headers={"Authorization": f"Bearer {other}"},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "jobs.lease_lost"


def test_heartbeat_reports_cancel_for_cancelled_job(hybrid_client: TestClient) -> None:
    token = _create_agent(hybrid_client)["token"]
    job_id = _enqueue(hybrid_client, "render.segment", Capability.FFMPEG)
    _lease(hybrid_client, token)

    async def _cancel(factory: Any) -> None:
        async with factory() as session:
            await session.execute(
                update(Job)
                .where(Job.id == job_id)
                .values(status=JobStatus.CANCELLED.value)
                .execution_options(synchronize_session=False)
            )
            await session.commit()

    _run_db(hybrid_client, _cancel)
    response = hybrid_client.post(
        f"/api/v1/agents/jobs/{job_id}/heartbeat",
        json={"progress": 0.5},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    assert response.json() == {"cancel": True}

"""Apoio dos testes de agente: app com área de troca falsa, render real pequeno e assinatura."""

import base64
import hashlib
import hmac
import json
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any, cast

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.api.main import create_app
from autochannel.config import Settings
from autochannel.db.engine import create_engine
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.render import Render
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects
from autochannel.jobs.queue import enqueue
from autochannel.jobs.types import Capability
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.timeline import (
    Caption,
    Clip,
    SceneEntry,
    Timeline,
    TimelineAudio,
    TimelineProfile,
)
from autochannel.secrets.kek import StaticKekProvider
from autochannel.storage.s3 import S3Storage
from tests.conftest import (
    HYBRID_BASE_URL,
    HYBRID_SETUP_TOKEN,
    complete_hybrid_setup,
    hybrid_security,
    migrated_db_url,
)

AGENT_BUCKET = "autochannel-test"
TEST_KEK = StaticKekProvider(b"k" * 32)
SECURITY = hybrid_security()
NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)
FRAMES = 47  # quadros da cena de teste (o agente tem de entregar exatamente isto)


@contextmanager
def hybrid_client(tmp_path: Path, s3: Any) -> Iterator[TestClient]:
    """App hybrid com a área de troca apontando para o S3 falso (moto)."""
    url = migrated_db_url(tmp_path)
    settings = Settings(
        deploy_profile="hybrid",
        AUTOCHANNEL_SETUP_TOKEN=HYBRID_SETUP_TOKEN,  # type: ignore[call-arg]
        database_url=url,
        run_worker=False,
        s3_bucket=AGENT_BUCKET,
        storage_root=(tmp_path / "storage").as_posix(),
    )
    app = create_app(
        SECURITY,
        kek_provider=TEST_KEK,
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )
    app.state.transfer_store = S3Storage(AGENT_BUCKET, client=s3)
    client = TestClient(app, base_url=HYBRID_BASE_URL)
    client.cookies.set("ac_token", SECURITY.token)
    with client:
        app_state(client).lease_timeout_s = 0.3
        complete_hybrid_setup(client)
        yield client


async def render_video(path: Path, frames: int) -> None:
    """Vídeo de teste com exatamente `frames` quadros (libx264, como o agente)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    await run_checked(
        [
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=1280x720:rate=30",
            "-frames:v",
            str(frames),
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            str(path),
        ],
        timeout_s=120,
    )


async def seed_segment_job(
    factory: async_sessionmaker[AsyncSession], storage_root: Path, *, caption: str | None
) -> tuple[uuid.UUID, uuid.UUID]:
    """Projeto, produção, uma cena com clipe real e um `render.segment` na fila.

    Devolve `(project_id, job_id)`. Com `caption`, a cena tem legenda (gera `.ass`).
    """
    clip_key = f"clips/{uuid.uuid4().hex}.mp4"
    await render_video(storage_root / clip_key, 60)
    clip_bytes = (storage_root / clip_key).read_bytes()
    async with factory() as session:
        project = await projects.create(
            session, {"name": "Canal", "slug": f"canal-{uuid.uuid4().hex[:8]}"}
        )
        production_id, script_id, scene_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PRODUCING",
                target_duration_s=2.0,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Script(
                id=script_id,
                project_id=project.id,
                production_id=production_id,
                version=1,
                kind="long",
                content={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Scene(
                id=scene_id,
                project_id=project.id,
                script_id=script_id,
                position=0,
                section="body",
                narration_text="Uma narração suficientemente longa.",
                target_duration_s=FRAMES / 30,
                content_hash="x",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        asset = Asset(
            id=uuid.uuid4(),
            project_id=project.id,
            kind="video",
            storage_key=clip_key,
            mime="video/mp4",
            size_bytes=len(clip_bytes),
            sha256=hashlib.sha256(clip_bytes).hexdigest(),
            duration_s=2.0,
            retention="until_published",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(asset)
        await session.flush()
        timeline = Timeline(
            profile=TimelineProfile(width=1280, height=720, fps=30),
            audio=TimelineAudio(asset_id=uuid.uuid4(), duration_s=FRAMES / 30),
            scenes=[
                SceneEntry(
                    scene_id=scene_id,
                    index=0,
                    start_frame=0,
                    frame_count=FRAMES,
                    clip=Clip(asset_id=asset.id, in_s=0.0, motion="fit"),
                    captions=[Caption(start_s=0.0, end_s=1.0, text=caption)] if caption else [],
                )
            ],
            total_frames=FRAMES,
        )
        render_id = uuid.uuid4()
        session.add(
            Render(
                id=render_id,
                project_id=project.id,
                production_id=production_id,
                variant="long_16x9",
                version=1,
                timeline=timeline.model_dump(mode="json"),
                timeline_hash="0" * 64,
                status="pending",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        job = await enqueue(
            session,
            "render.segment",
            {"render_id": str(render_id), "scene_id": str(scene_id), "position": 0},
            now=NOW,
            project_id=project.id,
            required_capability=Capability.FFMPEG,
        )
        await session.commit()
        return project.id, job.id


def create_agent(client: TestClient, name: str = "pc-da-sala") -> tuple[str, bytes]:
    """Cria um agente e devolve `(token, chave de assinatura)`."""
    response = client.post(
        "/api/v1/agents", json={"name": name, "capabilities": ["ffmpeg"], "slots": 1}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    return str(body["token"]), base64.b64decode(body["signing_key"])


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def lease(client: TestClient, token: str) -> Any:
    return client.post(
        "/api/v1/agents/lease",
        json={"capabilities": ["ffmpeg"], "slots_free": 1, "os": "linux"},
        headers=bearer(token),
    )


def signed_post(
    client: TestClient,
    key: bytes,
    path: str,
    job_id: str,
    payload: dict[str, Any],
    *,
    token: str,
    ts: int | None = None,
    signature: str | None = None,
) -> Any:
    """POST assinado como o cliente do agente faz: HMAC sobre os bytes enviados."""
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
    stamp = int(time.time()) if ts is None else ts
    sig = (
        signature
        or hmac.new(
            key,
            f"{stamp}.{job_id}.".encode() + hashlib.sha256(raw).hexdigest().encode(),
            hashlib.sha256,
        ).hexdigest()
    )
    headers = {
        **bearer(token),
        "Content-Type": "application/json",
        "X-AC-Timestamp": str(stamp),
        "X-AC-Signature": sig,
    }
    return client.post(f"/api/v1/agents/jobs/{job_id}/{path}", content=raw, headers=headers)


def seed(client: TestClient, tmp_path: Path, *, caption: str | None) -> tuple[uuid.UUID, uuid.UUID]:
    """Semeia o render de teste pelo portal do TestClient (sem kwargs no `portal.call`)."""
    seeding = partial(
        seed_segment_job,
        app_state(client).session_factory,
        tmp_path / "storage",
        caption=caption,
    )
    result: tuple[uuid.UUID, uuid.UUID] = call_on_portal(client, seeding)
    return result


def call_on_portal(client: TestClient, func: Callable[[], Awaitable[Any]]) -> Any:
    portal = client.portal
    assert portal is not None
    return portal.call(func)


def app_state(client: TestClient) -> Any:
    """Estado do app. O Starlette tipa `app` como ASGI genérico, então o acesso sai aqui."""
    return cast("Any", client.app).state


def call(client: TestClient, func: Callable[..., Awaitable[Any]], *args: Any) -> Any:
    """Roda uma corrotina no loop do TestClient (o portal só existe dentro do `with`)."""
    portal = client.portal
    assert portal is not None
    return portal.call(func, *args)

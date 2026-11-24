"""Variante com agendamento (F1-T29, passo 3): YouTube simulado por `httpx.MockTransport`.

O token e o cofre são trocados por um stub (o OAuth real é a etapa final); a API do YouTube
é um handler local que grava o que foi enviado. Nenhuma requisição sai da máquina.
"""

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.usage_record import UsageRecord
from autochannel.pipeline import publish
from autochannel.publishers.base import PublicationInput, RemoteStatus, UploadContext, UploadResult
from autochannel.publishers.quota import YOUTUBE, local_day
from autochannel.publishers.youtube.publisher import YouTubePublisher
from tests.e2e.conftest import wait_for
from tests.e2e.fakes import ScriptedLLM
from tests.e2e.flow import answer_compliance, create_project, jobs_summary, produce_to_review

STUB_CREDENTIAL = "test-key-0000"  # valor inventado, só para o E2E
SESSION = "https://upload.example/e2e-session"


class YouTubeRecorder:
    """Finge a API do YouTube: grava o `videos.insert`, o `PUT` do vídeo e o `thumbnails.set`."""

    def __init__(self) -> None:
        self.metadata: dict[str, Any] = {}
        self.thumbnail_videos: list[str] = []
        self.inserts = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if request.method == "POST" and "upload/youtube/v3/videos" in url:
            self.inserts += 1
            self.metadata = json.loads(request.content)
            return httpx.Response(200, headers={"Location": SESSION})
        if request.method == "PUT" and url == SESSION:
            return httpx.Response(200, json={"id": "vid-e2e-1"})
        if request.method == "POST" and "thumbnails/set" in url:
            self.thumbnail_videos.append(request.url.params["videoId"])
            return httpx.Response(200, json={})
        raise AssertionError(f"chamada inesperada à API do YouTube: {request.method} {url}")


@pytest.fixture
def youtube(monkeypatch: pytest.MonkeyPatch) -> YouTubeRecorder:
    recorder = YouTubeRecorder()
    transport = httpx.MockTransport(recorder.handler)

    class Publisher:
        platform = "youtube"
        capabilities = YouTubePublisher.capabilities

        async def validate(self, pub: PublicationInput) -> list[str]:
            return await YouTubePublisher().validate(pub)

        async def status(self, external_id: str, ctx: UploadContext) -> RemoteStatus:
            return RemoteStatus(state="done")

        async def upload(self, pub: PublicationInput, ctx: UploadContext) -> UploadResult:
            ctx.transport = transport
            return await YouTubePublisher().upload(pub, ctx)

    async def token(_session: Any, _ctx: Any, _account: Any) -> str:
        return STUB_CREDENTIAL

    monkeypatch.setattr(publish, "publisher_for", lambda platform: Publisher())
    monkeypatch.setattr(publish, "_access_token", token)
    return recorder


def _connect_audited_channel(db_path: Path, project_id: str) -> None:
    engine = create_sync_engine(f"sqlite:///{db_path}")
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            SocialAccount(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                platform="youtube",
                external_account_id="UC-e2e",
                status="connected",
                connected_at=now,
                extra={"api_audit_approved": True},
                created_at=now,
                updated_at=now,
            )
        )
    engine.dispose()


def _publication(db_path: Path) -> Publication | None:
    """A publicação da produção, se já existir (o job `publish.schedule` a cria)."""
    engine = create_sync_engine(f"sqlite:///{db_path}")
    with sessionmaker(engine)() as session:
        row = session.scalar(select(Publication))
        if row is not None:
            session.expunge(row)
    engine.dispose()
    return row


def test_scheduled_publication_reaches_youtube_with_the_right_metadata(
    e2e_client: TestClient,
    fake_providers: ScriptedLLM,
    youtube: YouTubeRecorder,
    tmp_path: Path,
) -> None:
    client = e2e_client
    projects = create_project(client)
    project_id = projects.rsplit("/", 1)[-1]
    _connect_audited_channel(tmp_path / "e2e.db", project_id)
    base = produce_to_review(client, projects)
    answer_compliance(client, base)
    package_ready_check = client.get(f"{base}/seo").status_code  # SEO e conformidade prontos
    assert package_ready_check == 200

    when = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    scheduled = client.post(f"{base}/actions/schedule", json={"scheduled_at": when.isoformat()})
    assert scheduled.status_code == 200, scheduled.text

    try:
        wait_for(lambda: client.get(base).json()["status"] == "PUBLISHED" or None, timeout=120)
    except AssertionError as error:
        raise AssertionError(f"{error}; jobs: {jobs_summary(client)}") from error

    # O que chegou à API do YouTube: publishAt em UTC, flags de conformidade e a thumbnail.
    assert youtube.inserts == 1
    status = youtube.metadata["status"]
    assert status["publishAt"] == when.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert status["privacyStatus"] == "private"
    assert status["containsSyntheticMedia"] is False
    assert status["selfDeclaredMadeForKids"] is False
    assert youtube.thumbnail_videos == ["vid-e2e-1"]

    row = _publication(tmp_path / "e2e.db")
    assert row is not None
    assert row.external_id == "vid-e2e-1"
    assert row.status == "scheduled_remote"
    assert row.scheduled_at is not None
    assert datetime.fromisoformat(str(row.scheduled_at)).replace(tzinfo=UTC) == when.replace(
        tzinfo=UTC
    )


def test_exhausted_quota_reschedules_the_upload_without_spending_attempts(
    e2e_client: TestClient,
    fake_providers: ScriptedLLM,
    youtube: YouTubeRecorder,
    tmp_path: Path,
) -> None:
    client = e2e_client
    projects = create_project(client)
    project_id = projects.rsplit("/", 1)[-1]
    _connect_audited_channel(tmp_path / "e2e.db", project_id)
    base = produce_to_review(client, projects)
    answer_compliance(client, base)

    # Cota do dia já no limite (9600 de 10000): o próximo upload não cabe.
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'e2e.db'}")
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            UsageRecord(
                project_id=uuid.UUID(project_id),
                provider=YOUTUBE.platform,
                metric="quota_units",
                quantity=9600,
                cost_usd=0,
                occurred_on=local_day(now, YOUTUBE),
            )
        )
    engine.dispose()

    when = (now + timedelta(days=1)).replace(microsecond=0)
    client.post(f"{base}/actions/schedule", json={"scheduled_at": when.isoformat()})

    def rescheduled() -> Publication | None:
        row = _publication(tmp_path / "e2e.db")
        if row is None:
            return None
        return row if row.status == "queued" and "reagendado" in row.last_error else None

    row = wait_for(rescheduled, timeout=180)
    assert youtube.inserts == 0  # nada foi enviado com a cota esgotada
    assert row.external_id is None

    engine = create_sync_engine(f"sqlite:///{tmp_path / 'e2e.db'}")
    with sessionmaker(engine)() as session:
        job = session.scalar(select(Job).where(Job.type == "publish.upload"))
    engine.dispose()
    assert job is not None
    assert job.status == "queued"
    assert job.attempts == 0  # adiar não gasta tentativa
    run_after = job.run_after if job.run_after.tzinfo else job.run_after.replace(tzinfo=UTC)
    assert run_after > now

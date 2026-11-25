"""Matriz de distribuição na API (F5-T01): matriz com bloqueios e agendamento sem duplicar."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.render import Render
from autochannel.db.models.social_account import SocialAccount
from tests.integration.api.test_compliance import _project, _seed_review


def _base(project_id: str, production_id: str) -> str:
    return f"/api/v1/projects/{project_id}/productions/{production_id}"


def _seed(tmp_path: Path, project_id: str, production_id: str) -> str:
    """Conta YouTube conectada e render horizontal pronto. Devolve o id da conta."""
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    account_id = uuid.uuid4()
    with factory() as session, session.begin():
        session.add(
            SocialAccount(
                id=account_id,
                project_id=uuid.UUID(project_id),
                platform="youtube",
                external_account_id="UC-canal",
                handle="@canal",
                status="connected",
                connected_at=utcnow(),
                extra={"api_audit_approved": True},
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
        asset = Asset(
            id=uuid.uuid4(),
            project_id=uuid.UUID(project_id),
            kind="render",
            storage_key="renders/out.mp4",
            mime="video/mp4",
            size_bytes=1,
            sha256="0" * 64,
            duration_s=4.0,
            retention="until_published",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        session.add(asset)
        session.flush()
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                production_id=uuid.UUID(production_id),
                variant="long_16x9",
                version=1,
                timeline={},
                timeline_hash="0" * 64,
                status="done",
                output_asset_id=asset.id,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
        )
    return str(account_id)


def _answer_compliance(api_client: TestClient, base: str) -> None:
    response = api_client.put(
        f"{base}/compliance/answers",
        json={
            "synthetic_content": False,
            "synthetic_reviewed": True,
            "made_for_kids": False,
            "kids_reviewed": True,
        },
    )
    assert response.status_code == 200, response.text


def test_matrix_marks_youtube_long_ready_and_short_blocked(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed(tmp_path, project_id, production_id)

    response = api_client.get(f"{_base(project_id, production_id)}/distribution")

    assert response.status_code == 200, response.text
    rows = {(r["platform"], r["format"]): r for r in response.json()}
    assert rows[("youtube", "long")]["status"] == "ready"
    assert rows[("youtube", "short")]["status"] == "blocked"
    assert "falta o render vertical" in rows[("youtube", "short")]["reason"]


def test_schedule_creates_one_publication_and_repeating_is_409(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    account_id = _seed(tmp_path, project_id, production_id)
    base = _base(project_id, production_id)
    _answer_compliance(api_client, base)
    body = [{"social_account_id": account_id, "format": "long", "scheduled_at": None}]

    first = api_client.post(f"{base}/distribution/actions/schedule", json=body)
    second = api_client.post(f"{base}/distribution/actions/schedule", json=body)

    assert first.status_code == 201, first.text
    assert second.status_code == 409
    assert second.json()["code"] == "publication.exists"
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session:
        publications = list(session.scalars(select(Publication)))
        jobs = list(session.scalars(select(Job).where(Job.type == "publish.upload")))
    assert len(publications) == 1
    assert publications[0].platform == "youtube"
    assert len(jobs) == 1
    # F5-T15: todo envio passa pelo limitador, isolado por conta.
    assert jobs[0].rate_key == f"youtube:{account_id}"
    # F5-T19: agendar pela matriz coloca a produção em "publicando" (antes ficava em REVIEW).
    with factory() as session:
        production = session.scalar(
            select(Production).where(Production.id == uuid.UUID(production_id))
        )
        assert production is not None
        assert production.status == "PUBLISHING"


def test_blocked_slot_cannot_be_scheduled(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    account_id = _seed(tmp_path, project_id, production_id)
    base = _base(project_id, production_id)
    _answer_compliance(api_client, base)
    body = [{"social_account_id": account_id, "format": "short", "scheduled_at": None}]

    response = api_client.post(f"{base}/distribution/actions/schedule", json=body)

    assert response.status_code == 409
    assert response.json()["code"] == "publication.blocked"


async def test_duplicate_insert_is_a_409_not_a_500(tmp_path: Path) -> None:
    """Dois cliques concorrentes passam do pré-check e batem no UNIQUE (F5-T22)."""
    import pytest
    from sqlalchemy.ext.asyncio import async_sessionmaker

    from autochannel.api.distribution.router import insert_publication
    from autochannel.db.engine import create_engine
    from autochannel.domain.errors import DomainError
    from tests.conftest import migrated_db_url

    engine = create_engine(migrated_db_url(tmp_path))
    factory = async_sessionmaker(engine, expire_on_commit=False)
    now = utcnow()
    async with factory() as session:
        from autochannel.db.repositories import projects

        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        production = Production(
            project_id=project.id,
            working_title="Sono",
            status="REVIEW",
            target_duration_s=480,
            formats=["long_16x9"],
            created_at=now,
            updated_at=now,
        )
        account = SocialAccount(
            project_id=project.id,
            platform="youtube",
            external_account_id="UC1",
            status="connected",
            connected_at=now,
            created_at=now,
            updated_at=now,
        )
        session.add_all([production, account])
        await session.flush()

        def new() -> Publication:
            return Publication(
                project_id=project.id,
                production_id=production.id,
                social_account_id=account.id,
                platform="youtube",
                format="long",
                status="queued",
                created_at=now,
                updated_at=now,
            )

        await insert_publication(session, new())
        with pytest.raises(DomainError) as info:
            await insert_publication(session, new())
        await session.commit()
    await engine.dispose()

    assert info.value.code == "publication.exists"
    assert info.value.status == 409

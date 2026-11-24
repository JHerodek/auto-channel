"""Tela Publicações (F5-T11): listagem, filtro, cancelar, tentar de novo e cota das contas."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.job import Job
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from tests.integration.api.test_compliance import _project, _seed_review


def _factory(tmp_path: Path):  # type: ignore[no-untyped-def]
    return sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))


def _add_publications(tmp_path: Path, project_id: str, production_id: str) -> dict[str, str]:
    factory = _factory(tmp_path)
    ids: dict[str, str] = {}
    with factory() as session, session.begin():
        yt = uuid.uuid4()
        tt = uuid.uuid4()
        for account_id, platform, label in ((yt, "youtube", "Canal"), (tt, "tiktok", "TikTok")):
            session.add(
                SocialAccount(
                    id=account_id,
                    project_id=uuid.UUID(project_id),
                    platform=platform,
                    external_account_id=label,
                    display_name=label,
                    status="connected",
                    connected_at=utcnow(),
                    capabilities={"native_schedule": platform == "youtube"},
                    extra={},
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
        session.flush()
        rows = {
            "queued": (yt, "youtube", "long", "queued"),
            "published": (yt, "youtube", "short", "uploaded"),
            "failed": (tt, "tiktok", "short", "failed"),
        }
        for key, (account_id, platform, fmt, status) in rows.items():
            pid = uuid.uuid4()
            ids[key] = str(pid)
            session.add(
                Publication(
                    id=pid,
                    project_id=uuid.UUID(project_id),
                    production_id=uuid.UUID(production_id),
                    social_account_id=account_id,
                    platform=platform,
                    format=fmt,
                    status=status,
                    use_native_schedule=False,
                    last_error="falhou no envio" if status == "failed" else "",
                    created_at=utcnow(),
                    updated_at=utcnow(),
                )
            )
        session.add(
            Job(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                type="publish.upload",
                status="queued",
                payload={"publication_id": ids["queued"]},
                idempotency_key=f"publish-upload:{ids['queued']}",
                required_capability="io",
                priority=100,
                run_after=utcnow(),
                attempts=0,
                max_attempts=3,
                created_at=utcnow(),
            )
        )
    return ids


def test_list_filters_by_platform_and_shows_the_production_title(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _add_publications(tmp_path, project_id, production_id)

    everything = api_client.get(f"/api/v1/projects/{project_id}/publications").json()
    only_tiktok = api_client.get(
        f"/api/v1/projects/{project_id}/publications", params={"platform": "tiktok"}
    ).json()

    assert len(everything["items"]) == 3
    assert {item["platform"] for item in only_tiktok["items"]} == {"tiktok"}
    assert everything["items"][0]["production_title"]


def test_cancel_queued_marks_the_job_cancelled_and_published_is_409(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    ids = _add_publications(tmp_path, project_id, production_id)

    ok = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['queued']}/actions/cancel"
    )
    refused = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['published']}/actions/cancel"
    )

    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "cancelled"
    assert refused.status_code == 409
    assert refused.json()["code"] == "publication.cannot_cancel"
    with _factory(tmp_path)() as session:
        job = session.scalar(
            select(Job).where(Job.idempotency_key == f"publish-upload:{ids['queued']}")
        )
    assert job is not None
    assert job.status == "cancelled"


def test_retry_only_for_failed_and_enqueues_a_new_upload(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    ids = _add_publications(tmp_path, project_id, production_id)

    ok = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['failed']}/actions/retry"
    )
    refused = api_client.post(
        f"/api/v1/projects/{project_id}/publications/{ids['queued']}/actions/retry"
    )

    assert ok.status_code == 202, ok.text
    assert refused.status_code == 409
    with _factory(tmp_path)() as session:
        jobs = list(session.scalars(select(Job).where(Job.type == "publish.upload")))
        row = session.get(Publication, uuid.UUID(ids["failed"]))
    assert any(ids["failed"] in str(job.payload) and job.status == "queued" for job in jobs)
    assert row is not None
    assert row.status == "queued"
    assert row.last_error == ""


def test_platforms_report_the_quota_of_each_account(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _add_publications(tmp_path, project_id, production_id)

    platforms = api_client.get(f"/api/v1/projects/{project_id}/platforms").json()

    by_platform = {item["platform"]: item for item in platforms}
    assert by_platform["youtube"]["quota"] is None
    tiktok = by_platform["tiktok"]["quota"]
    assert tiktok["limit"] == 15
    assert tiktok["used"] == 0
    assert tiktok["resets_at"] is None

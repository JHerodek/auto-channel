"""Calendário editorial (F3-T06, passo 1): listar por período e reagendar."""

import uuid
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from tests.integration.api.test_compliance import _project


def _seed(
    tmp_path: Path, project_id: str, scheduled_in_days: int, status: str = "queued"
) -> tuple[str, str]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    production_id, account_id, publication_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    now = utcnow()
    project = uuid.UUID(project_id)
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono e rotina",
                status="SCHEDULED",
                target_duration_s=480,
                formats=["long_16x9"],
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            SocialAccount(
                id=account_id,
                project_id=project,
                platform="youtube",
                external_account_id="UC-canal",
                status="connected",
                connected_at=now,
                extra={},
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Publication(
                id=publication_id,
                project_id=project,
                production_id=production_id,
                social_account_id=account_id,
                format="long",
                status=status,
                scheduled_at=now + timedelta(days=scheduled_in_days),
                use_native_schedule=True,
                created_at=now,
                updated_at=now,
            )
        )
    return str(publication_id), str(production_id)


def test_calendar_lists_publications_in_the_period(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    publication_id, _ = _seed(tmp_path, project_id, scheduled_in_days=10)
    start = (utcnow() + timedelta(days=9)).date().isoformat()
    end = (utcnow() + timedelta(days=11)).date().isoformat()

    body = api_client.get(
        f"/api/v1/projects/{project_id}/calendar", params={"from": start, "to": end}
    ).json()

    assert [item["publication_id"] for item in body["items"]] == [publication_id]
    assert body["items"][0]["title"] == "Sono e rotina"
    assert body["suggested_windows"] == [
        {"start": "12:00", "end": "15:00"},
        {"start": "18:00", "end": "21:00"},
    ]


def test_reschedule_moves_the_publication_and_enqueues_the_adjustment(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    publication_id, _ = _seed(tmp_path, project_id, scheduled_in_days=5)
    new_time = (utcnow() + timedelta(days=20)).replace(microsecond=0).isoformat()

    response = api_client.patch(
        f"/api/v1/projects/{project_id}/publications/{publication_id}",
        json={"scheduled_at": new_time},
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "queued"


def test_past_date_is_refused(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    publication_id, _ = _seed(tmp_path, project_id, scheduled_in_days=5)
    past = (utcnow() - timedelta(days=1)).isoformat()

    response = api_client.patch(
        f"/api/v1/projects/{project_id}/publications/{publication_id}",
        json={"scheduled_at": past},
    )

    assert response.status_code == 422
    assert response.json()["code"] == "calendar.date_in_past"


def test_published_publication_cannot_be_rescheduled(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    publication_id, _ = _seed(tmp_path, project_id, scheduled_in_days=5, status="published")
    future = (utcnow() + timedelta(days=3)).isoformat()

    response = api_client.patch(
        f"/api/v1/projects/{project_id}/publications/{publication_id}",
        json={"scheduled_at": future},
    )

    assert response.status_code == 409

"""Aba Histórico (F3-T04, passo 1): linha do tempo da produção em ordem decrescente."""

import uuid
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.approval import Approval
from autochannel.db.models.production import Production
from autochannel.db.models.script import Script
from tests.integration.api.test_compliance import _project


def test_history_lists_versions_and_approval_newest_first(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    production_id = uuid.uuid4()
    start = utcnow()
    project = uuid.UUID(project_id)
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono",
                status="SCRIPT_REVIEW",
                target_duration_s=480,
                formats=["long_16x9"],
                created_at=start,
                updated_at=start,
            )
        )
        session.flush()
        for version in (1, 2):
            when = start + timedelta(minutes=version)
            session.add(
                Script(
                    project_id=project,
                    production_id=production_id,
                    version=version,
                    kind="long",
                    content={},
                    model="fake",
                    created_at=when,
                    updated_at=when,
                )
            )
        session.add(
            Approval(
                project_id=project,
                production_id=production_id,
                stage="script",
                decision="approved",
                created_at=start + timedelta(minutes=3),
                updated_at=start + timedelta(minutes=3),
            )
        )

    body = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/history"
    ).json()

    labels = [item["label"] for item in body["items"]]
    assert labels == [
        "Aprovação: script (approved)",
        "Roteiro longo v2",
        "Roteiro longo v1",
    ]
    assert body["next_cursor"] is None


def test_history_paginates_with_a_cursor(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    production_id = uuid.uuid4()
    start = utcnow()
    project = uuid.UUID(project_id)
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono",
                status="SCRIPT_REVIEW",
                target_duration_s=480,
                formats=["long_16x9"],
                created_at=start,
                updated_at=start,
            )
        )
        session.flush()
        for version in (1, 2, 3):
            when = start + timedelta(minutes=version)
            session.add(
                Script(
                    project_id=project,
                    production_id=production_id,
                    version=version,
                    kind="long",
                    content={},
                    model="fake",
                    created_at=when,
                    updated_at=when,
                )
            )
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/history"

    first = api_client.get(base, params={"limit": 2}).json()
    second = api_client.get(base, params={"limit": 2, "cursor": first["next_cursor"]}).json()

    assert len(first["items"]) == 2
    assert [i["label"] for i in first["items"]] == ["Roteiro longo v3", "Roteiro longo v2"]
    assert [i["label"] for i in second["items"]] == ["Roteiro longo v1"]
    assert second["next_cursor"] is None


def test_get_script_version_returns_that_version_or_404(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    production_id = uuid.uuid4()
    now = utcnow()
    project = uuid.UUID(project_id)
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono",
                status="SCRIPT_REVIEW",
                target_duration_s=480,
                formats=["long_16x9"],
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Script(
                project_id=project,
                production_id=production_id,
                version=1,
                kind="long",
                content={"hook": "Durma bem", "summary": "", "cta": "", "disclaimer": ""},
                model="fake",
                created_at=now,
                updated_at=now,
            )
        )

    base = f"/api/v1/projects/{project_id}/productions/{production_id}/scripts"
    found = api_client.get(f"{base}/1")
    assert found.status_code == 200
    assert found.json()["version"] == 1
    assert found.json()["content"]["hook"] == "Durma bem"
    assert api_client.get(f"{base}/9").status_code == 404

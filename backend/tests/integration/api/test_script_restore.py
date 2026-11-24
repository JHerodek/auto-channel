"""Restaurar uma versão do roteiro cria uma nova versão (F3-T04, passo 3)."""

import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from tests.integration.api.test_compliance import _project

DISCLAIMER = "Não substitui um profissional de saúde."


def _seed_two_versions(tmp_path: Path, project_id: str) -> tuple[str, str]:
    """Produção em revisão com a v1 ("Durma bem") e a v2 atual ("Durma mal")."""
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
        current = None
        for version, hook in ((1, "Durma bem todas as noites"), (2, "Durma mal")):
            script_id = uuid.uuid4()
            session.add(
                Script(
                    id=script_id,
                    project_id=project,
                    production_id=production_id,
                    version=version,
                    kind="long",
                    content={
                        "hook": hook,
                        "summary": "Resumo.",
                        "cta": "Inscreva-se.",
                        "disclaimer": DISCLAIMER,
                    },
                    model="fake",
                    created_at=now,
                    updated_at=now,
                )
            )
            session.flush()
            for position in range(3):
                session.add(
                    Scene(
                        project_id=project,
                        script_id=script_id,
                        position=position,
                        section=("hook", "body", "cta")[position],
                        narration_text=f"Narração {version}.{position} sobre o sono.",
                        caption_text="",
                        visual_query_en="calm bedroom",
                        target_duration_s=30.0,
                        content_hash="0" * 64,
                        created_at=now,
                        updated_at=now,
                    )
                )
            current = script_id
        production = session.get(Production, production_id)
        assert production is not None
        production.current_script_id = current
    return str(production_id), str(current)


def test_restore_creates_version_three_with_the_text_of_version_one(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_two_versions(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"

    response = api_client.post(f"{base}/scripts/1/actions/restore")

    assert response.status_code == 200, response.text
    assert response.json()["version"] == 3
    versions = api_client.get(f"{base}/scripts").json()
    assert [v["version"] for v in versions] == [1, 2, 3]
    current = api_client.get(f"{base}/script").json()
    assert current["content"]["hook"] == "Durma bem todas as noites"


def test_restoring_an_unknown_version_is_404(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_two_versions(tmp_path, project_id)

    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/{production_id}/scripts/9/actions/restore"
    )

    assert response.status_code == 404

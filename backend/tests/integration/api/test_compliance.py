import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.seo_metadata import SeoMetadata
from autochannel.pipeline.script import scene_hash

DISCLAIMER = "Conteúdo informativo."


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono", "slug": "canal-sono"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed_review(tmp_path: Path, project_id: str) -> str:
    """Produção em revisão, com roteiro limpo e metadados de SEO (versão 1, sem respostas)."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    production_id, script_id = uuid.uuid4(), uuid.uuid4()
    now = utcnow()
    project = uuid.UUID(project_id)
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono",
                status="REVIEW",
                target_duration_s=480,
                current_script_id=script_id,
                formats=["long_16x9"],
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            Script(
                id=script_id,
                project_id=project,
                production_id=production_id,
                version=1,
                kind="long",
                content={"disclaimer": DISCLAIMER},
                guardrail_report=None,
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            SeoMetadata(
                project_id=project,
                production_id=production_id,
                platform="youtube",
                version=1,
                title="Como dormir melhor",
                description=f"Texto.\n\n{DISCLAIMER}",
                tags=["sono"],
                hashtags=["#sono"],
                category="Saúde",
                language="pt-BR",
                made_for_kids=False,
                synthetic_content=False,
                affiliate_block=False,
                extra={},
                created_at=now,
                updated_at=now,
            )
        )
        for position in range(16):
            section = "hook" if position == 0 else "cta" if position == 15 else "body"
            text = "Uma narração clara e curta que explica o assunto do vídeo."
            session.add(
                Scene(
                    project_id=project,
                    script_id=script_id,
                    position=position,
                    section=section,
                    narration_text=text,
                    caption_text="",
                    visual_source="stock",
                    visual_query_en="calm room",
                    target_duration_s=30.0,
                    content_hash=scene_hash(section, text, "", "calm room", 30.0),
                    created_at=now,
                    updated_at=now,
                )
            )
    engine.dispose()
    return str(production_id)


def test_schedule_is_blocked_until_the_user_answers(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"

    blocked = api_client.post(f"{base}/actions/schedule")
    assert blocked.status_code == 409, blocked.text
    body = blocked.json()
    assert body["code"] == "compliance.blocking"
    assert [e["field"] for e in body["errors"]] == ["made_for_kids"]

    answered = api_client.put(
        f"{base}/compliance/answers",
        json={
            "synthetic_content": False,
            "synthetic_reviewed": True,
            "made_for_kids": False,
            "kids_reviewed": True,
        },
    )
    assert answered.status_code == 200, answered.text
    assert answered.json()["version"] == 2

    released = api_client.post(f"{base}/actions/schedule")
    assert released.status_code == 200, released.text
    assert released.json()["status"] == "SCHEDULED"


def test_report_endpoint_lists_every_check(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    response = api_client.get(
        f"/api/v1/projects/{project_id}/productions/{production_id}/compliance"
    )
    assert response.status_code == 200, response.text
    codes = {item["code"] for item in response.json()["items"]}
    assert codes == {
        "synthetic_disclosure",
        "made_for_kids",
        "disclaimer",
        "stock_attribution",
        "guardrails",
        "seo_limits",
        "similar_to_previous",
        "stock_only",
        "mass_production",
        "affiliate_disclosure",
    }

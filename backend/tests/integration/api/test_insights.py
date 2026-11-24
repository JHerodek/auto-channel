"""API de insights (F4-T03): listar, aplicar e desfazer, com banco SQLite em arquivo."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.db.models.strategy_report import StrategyReport

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
INSIGHT_ID = str(uuid.uuid4())


def _project(client: TestClient, slug: str) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Insights", "slug": slug})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed(tmp_path: Path, project_id: str) -> str:
    """Um prompt global `script_long` e um relatório com um insight."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    project = uuid.UUID(project_id)
    report_id = uuid.uuid4()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            PromptTemplate(
                scope_type="global",
                scope_id=None,
                kind="script_long",
                name="default",
                version=2,
                system_prompt="Você é roteirista.",
                user_template="Tema: {{ topic }}",
                output_schema={"title": "ScriptOut"},
                variables=["topic"],
                is_active=True,
            )
        )
        session.add(
            StrategyReport(
                id=report_id,
                project_id=project,
                kind="retention_insights",
                period="d7",
                content={
                    "publication_id": str(uuid.uuid4()),
                    "discarded": 0,
                    "insights": [
                        {
                            "id": INSIGHT_ID,
                            "finding": "Queda de 27% na cena 2 da retenção",
                            "evidence": ["cena 2: 0,82 → 0,55"],
                            "recommendation": "Reforce o gancho da cena 2.",
                            "prompt_instruction": "Comece cada gancho com uma pergunta direta.",
                            "applied": False,
                        }
                    ],
                },
                model="fake-model",
                applied=False,
                created_at=NOW,
                updated_at=NOW,
            )
        )
    engine.dispose()
    return str(report_id)


def test_list_apply_and_revert_an_insight(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "canal-insights")
    _seed(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/insights"

    listed = api_client.get(base)
    assert listed.status_code == 200, listed.text
    assert listed.json()[0]["id"] == INSIGHT_ID
    assert listed.json()[0]["applied"] is False

    applied = api_client.post(f"{base}/{INSIGHT_ID}/actions/apply")
    assert applied.status_code == 200, applied.text
    assert applied.json()["applied"] is True

    again = api_client.post(f"{base}/{INSIGHT_ID}/actions/apply")
    assert again.status_code == 409

    reverted = api_client.post(f"{base}/{INSIGHT_ID}/actions/revert")
    assert reverted.status_code == 200, reverted.text
    assert reverted.json()["applied"] is False


def test_unknown_insight_is_404_and_other_project_cannot_see_it(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "canal-insights-a")
    _seed(tmp_path, project_id)
    other = _project(api_client, "canal-insights-b")

    assert (
        api_client.post(
            f"/api/v1/projects/{project_id}/insights/{uuid.uuid4()}/actions/apply"
        ).status_code
        == 404
    )
    assert api_client.get(f"/api/v1/projects/{other}/insights").json() == []

import copy
import uuid
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.pipeline.script import scene_hash

NARRATION = "Uma narração clara e curta que explica o assunto do vídeo."


def _scene(section: str) -> dict[str, Any]:
    return {
        "section": section,
        "narration_text": NARRATION,
        "caption_text": "legenda",
        "visual_query_en": "calm night bedroom",
        "target_duration_s": 30.0,
    }


def _body() -> dict[str, Any]:
    scenes = [_scene("hook"), *[_scene("body") for _ in range(14)], _scene("cta")]
    return {
        "hook": "Você acorda cansado?",
        "summary": "Resumo do vídeo.",
        "cta": "Inscreva-se.",
        "disclaimer": "Não substitui um profissional de saúde.",
        "scenes": scenes,
    }


def _project(client: TestClient) -> str:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono"})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed_review(
    tmp_path: Path,
    project_id: str,
    status: str = "SCRIPT_REVIEW",
    report: dict[str, Any] | None = None,
) -> tuple[str, str]:
    """Produção com a versão 1 do roteiro já gravada (a geração real é testada no pipeline)."""
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    production_id, script_id = uuid.uuid4(), uuid.uuid4()
    body = _body()
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=uuid.UUID(project_id),
                working_title="Sono",
                status=status,
                target_duration_s=480,
                current_script_id=script_id,
                formats=["long_16x9"],
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            Script(
                id=script_id,
                project_id=uuid.UUID(project_id),
                production_id=production_id,
                version=1,
                kind="long",
                content={"hook": body["hook"]},
                model="fake",
                guardrail_report=report,
                created_at=now,
                updated_at=now,
            )
        )
        for position, scene in enumerate(body["scenes"]):
            session.add(
                Scene(
                    project_id=uuid.UUID(project_id),
                    script_id=script_id,
                    position=position,
                    section=scene["section"],
                    narration_text=scene["narration_text"],
                    caption_text=scene["caption_text"],
                    visual_source="stock",
                    visual_query_en=scene["visual_query_en"],
                    target_duration_s=scene["target_duration_s"],
                    content_hash=scene_hash(
                        scene["section"],
                        scene["narration_text"],
                        scene["caption_text"],
                        scene["visual_query_en"],
                        scene["target_duration_s"],
                    ),
                    created_at=now,
                    updated_at=now,
                )
            )
    engine.dispose()
    return str(production_id), str(script_id)


def test_edit_creates_version_two_and_keeps_version_one(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_review(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"

    edited = copy.deepcopy(_body())
    edited["scenes"][2]["narration_text"] = "Uma frase editada pelo usuário para testar a versão."
    response = api_client.put(f"{base}/script", json=edited)
    assert response.status_code == 200, response.text
    assert response.json()["version"] == 2

    versions = api_client.get(f"{base}/scripts").json()
    assert [item["version"] for item in versions] == [1, 2]
    current = api_client.get(f"{base}/script").json()
    assert current["version"] == 2
    assert current["scenes"][2]["narration_text"].startswith("Uma frase editada")


def test_script_scene_rows_carry_the_scene_id(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_review(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"

    script_scenes = api_client.get(f"{base}/script").json()["scenes"]
    listed = api_client.get(f"{base}/scenes").json()

    assert [item["id"] for item in script_scenes] == [item["id"] for item in listed]
    assert len({item["id"] for item in script_scenes}) == len(script_scenes)


def test_edit_outside_review_is_409(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_review(tmp_path, project_id, status="PRODUCING")
    response = api_client.put(
        f"/api/v1/projects/{project_id}/productions/{production_id}/script", json=_body()
    )
    assert response.status_code == 409
    assert response.json()["code"] == "script.not_editable"


BLOCKING = {
    "severity": "blocking",
    "findings": [
        {
            "rule": "cure_claim",
            "severity": "blocking",
            "scene_position": 3,
            "excerpt": "cura",
            "suggestion": "Troque por linguagem de bem-estar.",
        }
    ],
}
CLEAN = {"severity": "none", "findings": []}


def test_approve_is_blocked_by_blocking_report(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_review(tmp_path, project_id, report=BLOCKING)
    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/{production_id}/actions/approve-script"
    )
    assert response.status_code == 409
    body = response.json()
    assert body["code"] == "guardrails.blocking"
    assert body["errors"] == [
        {"field": "scenes[3]", "message": "cure_claim: Troque por linguagem de bem-estar."}
    ]


def test_clean_report_allows_approval(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_review(tmp_path, project_id, report=CLEAN)
    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/{production_id}/actions/approve-script"
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "PRODUCING"


def test_edit_resets_report_and_approval_waits_for_it(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_review(tmp_path, project_id, report=BLOCKING)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"
    edited = copy.deepcopy(_body())
    edited["scenes"][3]["narration_text"] = "Uma frase revisada e sem alegação de cura nenhuma."
    assert api_client.put(f"{base}/script", json=edited).status_code == 200
    response = api_client.post(f"{base}/actions/approve-script")
    assert response.status_code == 409
    assert response.json()["code"] == "guardrails.pending"


def test_get_script_exposes_the_guardrail_report(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_review(tmp_path, project_id, report=BLOCKING)
    response = api_client.get(f"/api/v1/projects/{project_id}/productions/{production_id}/script")
    assert response.status_code == 200
    assert response.json()["guardrail_report"]["severity"] == "blocking"


def test_seo_api_validates_and_versions(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id, _ = _seed_review(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}/seo"
    assert api_client.get(base).status_code == 404
    too_long = {"title": "a" * 101, "description": "x", "tags": [], "hashtags": []}
    rejected = api_client.put(base, json=too_long)
    assert rejected.status_code == 422
    assert rejected.json()["code"] == "seo.invalid"
    ok = {
        "title": "Como dormir melhor",
        "description": "Texto.",
        "tags": ["sono"],
        "hashtags": ["#sono"],
        "category": "Saúde",
    }
    assert api_client.put(base, json=ok).json()["version"] == 1
    assert api_client.put(base, json={**ok, "title": "Outro título"}).json()["version"] == 2
    assert api_client.get(base).json()["title"] == "Outro título"

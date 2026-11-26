"""API de ganchos (F4-T06): desempenho por tipo, exemplos e "Usar como diretriz", com banco real."""

import asyncio
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.production import Production
from autochannel.db.models.publication import Publication
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.voiceover import Voiceover

CAPTURED = datetime(2026, 11, 24, tzinfo=UTC)
CURVE = [0.6, 0.5, 0.4, 0.3]  # 4 pontos: 15 s de um vídeo de 60 s cai no ponto 1 → 0,6
QUESTION = "Você já acordou cansado?"
STATISTIC = "80% das pessoas dormem mal"


def _project(client: TestClient, name: str) -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _seed(
    db_file: Path, project_id: str, videos: list[tuple[str, float, list[float] | None]]
) -> None:
    """Um vídeo por item: (gancho, avg_view_pct, curva). Roteiro com hook e cta, áudio de 60 s."""

    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        pid = uuid.UUID(project_id)
        async with factory() as session:
            account_id = uuid.uuid4()
            session.add(
                SocialAccount(
                    id=account_id,
                    project_id=pid,
                    platform="youtube",
                    external_account_id=f"UC-{account_id.hex[:8]}",
                    status="connected",
                    connected_at=CAPTURED,
                    extra={},
                    created_at=CAPTURED,
                    updated_at=CAPTURED,
                )
            )
            for hook_text, avg_pct, curve in videos:
                production_id = uuid.uuid4()
                script_id = uuid.uuid4()
                session.add(
                    Production(
                        id=production_id,
                        project_id=pid,
                        working_title="Vídeo",
                        status="published",
                        target_duration_s=60,
                        current_script_id=script_id,
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
                session.add(
                    Script(
                        id=script_id,
                        project_id=pid,
                        production_id=production_id,
                        version=1,
                        kind="long",
                        content={},
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
                await session.flush()
                session.add(
                    Scene(
                        id=uuid.uuid4(),
                        project_id=pid,
                        script_id=script_id,
                        position=1,
                        section="hook",
                        narration_text=hook_text,
                        target_duration_s=5.0,
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
                session.add(
                    Scene(
                        id=uuid.uuid4(),
                        project_id=pid,
                        script_id=script_id,
                        position=2,
                        section="cta",
                        narration_text="Inscreva-se no canal",
                        target_duration_s=5.0,
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
                voiceover_id = uuid.uuid4()
                session.add(
                    Voiceover(
                        id=voiceover_id,
                        project_id=pid,
                        production_id=production_id,
                        script_id=script_id,
                        provider="fake",
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
                await session.flush()
                session.add(
                    AudioMaster(
                        id=uuid.uuid4(),
                        project_id=pid,
                        production_id=production_id,
                        voiceover_id=voiceover_id,
                        duration_s=60.0,
                        scene_boundaries=[],
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
                await session.flush()
                publication_id = uuid.uuid4()
                session.add(
                    Publication(
                        id=publication_id,
                        project_id=pid,
                        production_id=production_id,
                        social_account_id=account_id,
                        format="long",
                        status="uploaded",
                        external_id=f"vid-{publication_id.hex[:6]}",
                        published_at=CAPTURED,
                        use_native_schedule=True,
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
                await session.flush()
                session.add(
                    AnalyticsSnapshot(
                        id=uuid.uuid4(),
                        project_id=pid,
                        publication_id=publication_id,
                        window="d7",
                        captured_at=CAPTURED,
                        views=100,
                        watch_time_min=1.0,
                        avg_view_duration_s=30.0,
                        avg_view_pct=avg_pct,
                        impressions=100,
                        ctr=0.05,
                        likes=0,
                        comments=0,
                        shares=0,
                        subs_gained=0,
                        retention_curve=curve,
                        created_at=CAPTURED,
                        updated_at=CAPTURED,
                    )
                )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def _question_videos() -> list[tuple[str, float, list[float] | None]]:
    return [
        (QUESTION, 0.52, CURVE),
        (QUESTION, 0.48, CURVE),
        ("Você sabia que dormir é vital?", 0.56, None),  # sem curva: não entra na retenção
    ]


def test_empty_project_lists_every_type_without_data(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Ganchos Vazio")
    response = api_client.get(f"/api/v1/projects/{project_id}/strategy/hooks")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["min_samples"] == 3
    assert body["sample_size"] == 0
    assert body["examples"] == []
    assert [t["hook_type"] for t in body["types"]] == ["question", "statistic", "story", "claim"]
    assert all(t["enough_data"] is False for t in body["types"])
    assert all(t["mean_avg_view_pct"] is None for t in body["types"])


def test_question_means_shown_and_few_samples_hidden(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "Canal Ganchos")
    _seed(
        tmp_path / "api.db",
        project_id,
        [*_question_videos(), (STATISTIC, 0.40, CURVE), (STATISTIC, 0.44, CURVE)],
    )
    body = api_client.get(f"/api/v1/projects/{project_id}/strategy/hooks").json()

    by_type = {t["hook_type"]: t for t in body["types"]}
    question = by_type["question"]
    assert question["sample_size"] == 3
    assert question["enough_data"] is True
    assert question["mean_avg_view_pct"] == pytest.approx(0.52)
    # retenção aos 15 s só entra quando há curva: 2 de 3 vídeos, ambos em 0,6
    assert question["mean_retention_15s"] == pytest.approx(0.6)
    statistic = by_type["statistic"]
    assert statistic["sample_size"] == 2
    assert statistic["enough_data"] is False
    assert statistic["mean_avg_view_pct"] is None
    assert statistic["mean_retention_15s"] is None


def test_examples_are_the_best_real_hooks(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "Canal Ganchos Exemplos")
    _seed(tmp_path / "api.db", project_id, _question_videos())
    body = api_client.get(f"/api/v1/projects/{project_id}/strategy/hooks").json()

    assert body["examples"][0] == {
        "text": "Você sabia que dormir é vital?",
        "hook_type": "question",
        "avg_view_pct": 0.56,
    }
    assert len(body["examples"]) == 3


def test_data_from_other_project_is_not_counted(api_client: TestClient, tmp_path: Path) -> None:
    mine = _project(api_client, "Canal Ganchos A")
    other = _project(api_client, "Canal Ganchos B")
    _seed(tmp_path / "api.db", other, _question_videos())

    body = api_client.get(f"/api/v1/projects/{mine}/strategy/hooks").json()
    assert body["sample_size"] == 0


def test_use_as_directive_creates_new_template_version(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "Canal Ganchos Diretriz")
    _seed(tmp_path / "api.db", project_id, _question_videos())
    url = f"/api/v1/projects/{project_id}/strategy/hooks/actions/apply-directive"

    first = api_client.post(url, json={"hook_type": "question"})
    assert first.status_code == 200, first.text
    assert first.json()["version"] == 1

    insights = api_client.get(f"/api/v1/projects/{project_id}/insights").json()
    assert insights[0]["prompt_instruction"] == "Prefira ganchos do tipo pergunta"
    assert insights[0]["applied"] is True


def test_apply_directive_twice_is_rejected_without_a_duplicate_report(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "Canal Ganchos Repetido")
    _seed(tmp_path / "api.db", project_id, _question_videos())
    url = f"/api/v1/projects/{project_id}/strategy/hooks/actions/apply-directive"
    assert api_client.post(url, json={"hook_type": "question"}).status_code == 200

    second = api_client.post(url, json={"hook_type": "question"})

    assert second.status_code == 409, second.text
    assert second.json()["code"] == "strategy.directive_already_applied"
    insights = api_client.get(f"/api/v1/projects/{project_id}/insights").json()
    assert len(insights) == 1


def test_apply_directive_needs_enough_data(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "Canal Ganchos Poucos")
    _seed(tmp_path / "api.db", project_id, [(QUESTION, 0.5, CURVE)])
    url = f"/api/v1/projects/{project_id}/strategy/hooks/actions/apply-directive"

    response = api_client.post(url, json={"hook_type": "question"})

    assert response.status_code == 409, response.text
    assert response.json()["code"] == "strategy.not_enough_data"
    assert api_client.get(f"/api/v1/projects/{project_id}/insights").json() == []


def test_apply_directive_rejects_unknown_hook_type(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Ganchos Invalido")
    response = api_client.post(
        f"/api/v1/projects/{project_id}/strategy/hooks/actions/apply-directive",
        json={"hook_type": "pergunta-livre"},
    )
    assert response.status_code == 422


def _publish_elsewhere(db_file: Path, project_id: str, *, platform: str, avg_pct: float) -> None:
    """Republica a primeira produção do projeto em outra conta, com o seu snapshot d7."""

    async def run() -> None:
        from sqlalchemy import select

        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        pid = uuid.UUID(project_id)
        async with factory() as session:
            first = (
                await session.scalars(select(Publication).where(Publication.project_id == pid))
            ).first()
            assert first is not None
            account_id = uuid.uuid4()
            session.add(
                SocialAccount(
                    id=account_id,
                    project_id=pid,
                    platform=platform,
                    external_account_id=f"X-{account_id.hex[:8]}",
                    status="connected",
                    connected_at=CAPTURED,
                    extra={},
                    created_at=CAPTURED,
                    updated_at=CAPTURED,
                )
            )
            await session.flush()
            publication_id = uuid.uuid4()
            session.add(
                Publication(
                    id=publication_id,
                    project_id=pid,
                    production_id=first.production_id,
                    social_account_id=account_id,
                    platform=platform,
                    format="long",
                    status="uploaded",
                    external_id=f"dup-{publication_id.hex[:6]}",
                    published_at=CAPTURED,
                    use_native_schedule=True,
                    created_at=CAPTURED,
                    updated_at=CAPTURED,
                )
            )
            await session.flush()
            session.add(
                AnalyticsSnapshot(
                    id=uuid.uuid4(),
                    project_id=pid,
                    publication_id=publication_id,
                    window="d7",
                    captured_at=CAPTURED,
                    views=100,
                    watch_time_min=1.0,
                    avg_view_duration_s=30.0,
                    avg_view_pct=avg_pct,
                    impressions=100,
                    ctr=0.05,
                    likes=0,
                    comments=0,
                    shares=0,
                    subs_gained=0,
                    retention_curve=None,
                    created_at=CAPTURED,
                    updated_at=CAPTURED,
                )
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def test_production_in_two_youtube_accounts_counts_once(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client, "Canal Ganchos Dup")
    db_file = tmp_path / "api.db"
    _seed(db_file, project_id, [(QUESTION, 0.40, CURVE)])
    _publish_elsewhere(db_file, project_id, platform="youtube", avg_pct=0.60)
    _publish_elsewhere(db_file, project_id, platform="tiktok", avg_pct=0.99)

    body = api_client.get(f"/api/v1/projects/{project_id}/strategy/hooks").json()

    assert body["sample_size"] == 1  # uma produção, não três publicações
    question = {t["hook_type"]: t for t in body["types"]}["question"]
    assert question["sample_size"] == 1
    assert body["examples"][0]["avg_view_pct"] == pytest.approx(0.50)  # média das 2 do YouTube

"""Insights de retenção (F4-T03) com SQLite em arquivo e FakeLLM: gerar, aplicar e desfazer."""

import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.audio_master import AudioMaster
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.production import Production
from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.db.models.publication import Publication
from autochannel.db.models.script import Script
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.db.models.voiceover import Voiceover
from autochannel.db.repositories import projects
from autochannel.domain.errors import DomainError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import insights as insights_job
from autochannel.pipeline import script as script_job
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.prompts.loader import seed_prompts
from autochannel.providers.llm.prompts.resolver import get_active_template
from autochannel.providers.llm.prompts.schemas import InsightBatch
from autochannel.providers.registry import ProviderRegistry

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
NARRATION = "Uma narração clara e curta que explica o assunto do vídeo."
GROUNDED: dict[str, Any] = {
    "finding": "Queda de 27% na cena 2 da retenção",
    "evidence": ["cena 2: 0,82 → 0,55"],
    "recommendation": "Reforce o gancho da cena 2.",
    "prompt_instruction": "Comece cada gancho com uma pergunta direta.",
}
INVENTED: dict[str, Any] = {
    "finding": "Queda de 90% logo no início do vídeo",
    "evidence": ["cena 1: 1,00 → 0,82"],
    "recommendation": "Troque a abertura inteira.",
    "prompt_instruction": "Abra o vídeo com um susto.",
}
SECOND_GROUNDED: dict[str, Any] = {
    "finding": "Queda de 15% no fim da cena 3",
    "evidence": ["cena 3: 0,55 → 0,40"],
    "recommendation": "Feche cada vídeo com um resumo.",
    "prompt_instruction": "Feche o vídeo com um resumo de uma frase.",
}


def _scene(section: str) -> dict[str, Any]:
    return {
        "section": section,
        "narration_text": NARRATION,
        "caption_text": "legenda",
        "visual_query_en": "calm night bedroom",
        "target_duration_s": 30.0,
    }


def _script() -> dict[str, Any]:
    body = [_scene("body") for _ in range(14)]
    return {
        "hook": "Você acorda cansado?",
        "summary": "Resumo do vídeo.",
        "cta": "Inscreva-se.",
        "disclaimer": "Não substitui um profissional de saúde.",
        "scenes": [_scene("hook"), *body, _scene("cta")],
    }


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "insights.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def _seed(factory: async_sessionmaker[AsyncSession]) -> dict[str, uuid.UUID]:
    """Produção com roteiro, áudio mestre (cenas em 0, 45 e 150 s), conta e snapshot D+7 com curva.

    A curva dá queda de 18 pontos na cena 1, 27 na cena 2 e 15 na cena 3.
    """
    ids = {name: uuid.uuid4() for name in ("production", "script", "voice", "account", "pub")}
    scene_ids = [str(uuid.uuid4()) for _ in range(3)]
    async with factory() as session:
        await seed_prompts(session)
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        project_id = project.id
        await session.flush()
        session.add(
            Production(
                id=ids["production"],
                project_id=project_id,
                working_title="Sono",
                status="PUBLISHED",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Script(
                id=ids["script"],
                project_id=project_id,
                production_id=ids["production"],
                version=1,
                kind="long",
                content={"hook": "Você acorda cansado?"},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Voiceover(
                id=ids["voice"],
                project_id=project_id,
                production_id=ids["production"],
                script_id=ids["script"],
                provider="fake",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            AudioMaster(
                project_id=project_id,
                production_id=ids["production"],
                voiceover_id=ids["voice"],
                duration_s=300.0,
                scene_boundaries=[
                    {"scene_id": scene_ids[0], "start_s": 0.0, "end_s": 45.0},
                    {"scene_id": scene_ids[1], "start_s": 45.0, "end_s": 150.0},
                    {"scene_id": scene_ids[2], "start_s": 150.0, "end_s": 300.0},
                ],
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            SocialAccount(
                id=ids["account"],
                project_id=project_id,
                platform="youtube",
                external_account_id="UC-insights",
                status="connected",
                connected_at=NOW,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Publication(
                id=ids["pub"],
                project_id=project_id,
                production_id=ids["production"],
                social_account_id=ids["account"],
                format="long",
                status="uploaded",
                external_id="vid-insights",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            AnalyticsSnapshot(
                project_id=project_id,
                publication_id=ids["pub"],
                captured_at=NOW,
                window="d7",
                views=112,
                retention_curve=[
                    1.0,
                    0.91,
                    0.82,
                    0.7814,
                    0.7429,
                    0.7043,
                    0.6657,
                    0.6271,
                    0.5886,
                    0.55,
                    0.535,
                    0.52,
                    0.505,
                    0.49,
                    0.475,
                    0.46,
                    0.445,
                    0.43,
                    0.415,
                    0.4,
                ],
            )
        )
        await session.commit()
    ids["project"] = project_id
    return ids


def _patch_llm(monkeypatch: pytest.MonkeyPatch, fake: FakeLLMProvider) -> None:
    async def fake_llm(self: ProviderRegistry, _project_id: uuid.UUID) -> FakeLLMProvider:
        return fake

    monkeypatch.setattr(ProviderRegistry, "llm", fake_llm)


def _ctx(factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID) -> JobContext:
    return JobContext(uuid.uuid4(), "insights.generate", "test", factory, project_id=project_id)


async def _generate(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch, responses: list[Any]
) -> tuple[dict[str, uuid.UUID], FakeLLMProvider, async_sessionmaker[AsyncSession]]:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory)
    fake = FakeLLMProvider(responses)
    _patch_llm(monkeypatch, fake)
    await insights_job.generate_insights(
        _ctx(factory, ids["project"]), {"publication_id": str(ids["pub"])}
    )
    return ids, fake, factory


async def _report(factory: async_sessionmaker[AsyncSession]) -> StrategyReport:
    async with factory() as session:
        report: StrategyReport | None = await session.scalar(select(StrategyReport))
        assert report is not None
        return report


async def test_generation_keeps_only_insights_grounded_in_the_drops(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    responses = [{"insights": [GROUNDED, INVENTED]}]
    _, fake, factory = await _generate(engine, monkeypatch, responses)

    assert fake.calls[0].schema is InsightBatch
    assert "Cena 2" in fake.calls[0].user
    assert "0,82 → 0,55" in fake.calls[0].user
    report = await _report(factory)
    assert report.kind == "retention_insights"
    assert report.applied is False
    assert len(report.content["insights"]) == 1
    assert report.content["insights"][0]["finding"] == GROUNDED["finding"]
    assert report.content["discarded"] == 1


async def test_apply_creates_a_new_override_and_revert_goes_back_to_the_previous(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids, _, factory = await _generate(engine, monkeypatch, [{"insights": [GROUNDED]}])
    report = await _report(factory)

    async with factory() as session:
        before = await get_active_template(session, "script_long", ids["project"])
        assert before.scope_type == "global"
        assert before.version == 2

    async with factory() as session:
        template = await insights_job.apply_insight(
            session,
            project_id=ids["project"],
            report_id=report.id,
            insight_index=0,
            now=NOW,
        )
        await session.commit()
        applied_id = template.id
    async with factory() as session:
        active = await get_active_template(session, "script_long", ids["project"])
        assert active.id == applied_id
        assert active.scope_type == "project"
        assert active.version == 1
        assert GROUNDED["prompt_instruction"] in active.system_prompt
        assert "Diretrizes aprendidas:" in active.system_prompt
        audit = await session.scalar(select(AuditLog).where(AuditLog.action == "insight.apply"))
        assert audit is not None
        assert audit.entity_id == str(report.id)

    async with factory() as session:
        stored = await session.scalar(select(StrategyReport))
        assert stored is not None
        assert stored.applied is True
        assert stored.content["insights"][0]["applied"] is True

    async with factory() as session:
        with pytest.raises(DomainError) as blocked:
            await insights_job.apply_insight(
                session,
                project_id=ids["project"],
                report_id=report.id,
                insight_index=0,
                now=NOW,
            )
        assert blocked.value.status == 409
        await session.rollback()

    async with factory() as session:
        await insights_job.revert_insight(
            session,
            project_id=ids["project"],
            report_id=report.id,
            insight_index=0,
            now=NOW,
        )
        await session.commit()
    async with factory() as session:
        restored = await get_active_template(session, "script_long", ids["project"])
        assert restored.scope_type == "global"
        assert restored.version == 2
        assert "Diretrizes aprendidas:" not in restored.system_prompt
        # a versão aplicada continua gravada, só deixou de estar ativa
        kept = await session.get(PromptTemplate, applied_id)
        assert kept is not None
        assert kept.is_active is False


async def test_next_script_request_carries_the_directive(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids, _, factory = await _generate(engine, monkeypatch, [{"insights": [GROUNDED]}])
    report = await _report(factory)
    async with factory() as session:
        await insights_job.apply_insight(
            session,
            project_id=ids["project"],
            report_id=report.id,
            insight_index=0,
            now=NOW,
        )
        await session.commit()

    fake = FakeLLMProvider([_script()])
    _patch_llm(monkeypatch, fake)
    async with factory() as session:
        production = await session.get(Production, ids["production"])
        assert production is not None
        production.status = "IDEA_APPROVED"
        await session.commit()
    await script_job.generate_script(
        _ctx(factory, ids["project"]), {"production_id": str(ids["production"])}
    )

    assert len(fake.calls) == 1
    assert GROUNDED["prompt_instruction"] in fake.calls[0].system


async def test_previous_applied_version_is_never_changed(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids, _, factory = await _generate(
        engine, monkeypatch, [{"insights": [GROUNDED, SECOND_GROUNDED]}]
    )
    report = await _report(factory)

    async with factory() as session:
        first = await insights_job.apply_insight(
            session, project_id=ids["project"], report_id=report.id, insight_index=0, now=NOW
        )
        await session.commit()
        first_id, first_system = first.id, first.system_prompt
    async with factory() as session:
        second = await insights_job.apply_insight(
            session, project_id=ids["project"], report_id=report.id, insight_index=1, now=NOW
        )
        await session.commit()
        assert second.version == 2
        assert SECOND_GROUNDED["prompt_instruction"] in second.system_prompt
        assert GROUNDED["prompt_instruction"] in second.system_prompt
    async with factory() as session:
        untouched = await session.get(PromptTemplate, first_id)
        assert untouched is not None
        assert untouched.system_prompt == first_system
        assert SECOND_GROUNDED["prompt_instruction"] not in untouched.system_prompt
    async with factory() as session:
        with pytest.raises(DomainError) as not_latest:
            await insights_job.revert_insight(
                session, project_id=ids["project"], report_id=report.id, insight_index=0, now=NOW
            )
        assert not_latest.value.code == "insight.revert_not_latest"
        await session.rollback()
    async with factory() as session:
        await insights_job.revert_insight(
            session, project_id=ids["project"], report_id=report.id, insight_index=1, now=NOW
        )
        await session.commit()
    async with factory() as session:
        active = await get_active_template(session, "script_long", ids["project"])
        assert active.id == first_id


async def test_generation_refuses_a_publication_of_another_project(
    engine: AsyncEngine, monkeypatch: pytest.MonkeyPatch
) -> None:
    from autochannel.jobs.errors import PermanentError

    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory)
    _patch_llm(monkeypatch, FakeLLMProvider([{"insights": [GROUNDED]}]))

    with pytest.raises(PermanentError) as info:
        await insights_job.generate_insights(
            _ctx(factory, uuid.uuid4()), {"publication_id": str(ids["pub"])}
        )
    assert info.value.code == "publication.not_found"

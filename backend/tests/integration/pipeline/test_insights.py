# ruff: noqa: F811  (o fixture `engine` é reimportado de propósito)
"""Insights de retenção com banco real e LLM falso (F4-T03)."""

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.prompt_template import PromptTemplate
from autochannel.db.models.publication import Publication
from autochannel.db.models.social_account import SocialAccount
from autochannel.db.models.strategy_report import StrategyReport
from autochannel.domain.errors import DomainError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import insights
from autochannel.pipeline.retention import SceneDrop
from autochannel.providers.llm.fake import FakeLLMProvider
from autochannel.providers.llm.prompts.loader import seed_prompts
from autochannel.providers.llm.prompts.resolver import get_active_template

NOW = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
CURVE = [0.9] * 100
CURVE[14] = 0.82
CURVE[49] = 0.55


async def _project_with_video(factory: async_sessionmaker[AsyncSession]) -> uuid.UUID:
    async with factory() as session:
        project = Project(
            id=uuid.uuid4(),
            name="Canal Sono",
            slug=f"sono-{uuid.uuid4().hex[:6]}",
            language="pt-BR",
            timezone="America/Sao_Paulo",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(project)
        await session.flush()
        production_id = uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="PUBLISHED",
                target_duration_s=300.0,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        account_id = uuid.uuid4()
        session.add(
            SocialAccount(
                id=account_id,
                project_id=project.id,
                platform="youtube",
                external_account_id=f"UC-{account_id.hex[:8]}",
                status="connected",
                connected_at=NOW,
                extra={},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        publication_id = uuid.uuid4()
        session.add(
            Publication(
                id=publication_id,
                project_id=project.id,
                production_id=production_id,
                social_account_id=account_id,
                format="long",
                status="uploaded",
                external_id="vid-sono",
                published_at=NOW,
                use_native_schedule=True,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            AnalyticsSnapshot(
                id=uuid.uuid4(),
                project_id=project.id,
                publication_id=publication_id,
                window="d7",
                captured_at=NOW,
                views=1200,
                watch_time_min=10.0,
                avg_view_duration_s=60.0,
                avg_view_pct=0.4,
                impressions=1000,
                ctr=0.05,
                likes=0,
                comments=0,
                shares=0,
                subs_gained=1,
                retention_curve=CURVE,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return project.id


def _drops() -> list[SceneDrop]:
    return [
        SceneDrop("s1", 1, 0.0, 0.15, 1.0, 0.82, 0.18),
        SceneDrop("s2", 2, 0.15, 0.5, 0.82, 0.55, 0.27),
    ]


async def test_generate_keeps_only_grounded_insights(
    engine: AsyncEngine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project_with_video(factory)
    async with factory() as session:
        await seed_prompts(session)
        await session.commit()

    fake = FakeLLMProvider(
        responses=[
            {
                "insights": [
                    {
                        "finding": "Queda de 27% na cena 2 logo após o gancho",
                        "evidence": ["cena 2: 0,82 → 0,55", "queda 27%"],
                        "recommendation": "Abra a cena 2 com uma pergunta",
                        "prompt_instruction": "Comece a cena 2 com uma pergunta direta",
                    },
                    {
                        "finding": "A retenção despenca 90% no meio do vídeo",
                        "evidence": ["queda de 90%"],
                        "recommendation": "Corte o meio do vídeo",
                        "prompt_instruction": "Encurte o meio do roteiro",
                    },
                ]
            }
        ]
    )

    class _Registry:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def llm(self, project_id: uuid.UUID) -> FakeLLMProvider:
            return fake

    async def retention(session: AsyncSession, production_id: uuid.UUID, curve: list[float]):
        return 300.0, _drops(), {}

    monkeypatch.setattr(insights, "ProviderRegistry", _Registry)
    monkeypatch.setattr(insights, "retention_drops", retention)
    ctx = JobContext(uuid.uuid4(), "insights.generate", "test", factory, project_id=project_id)

    result = await insights.generate_insights(ctx, {"project_id": str(project_id)})

    assert result == {"generated": 1, "discarded": 1}
    assert len(fake.calls) == 1
    async with factory() as session:
        report = await session.scalar(
            select(StrategyReport).where(StrategyReport.project_id == project_id)
        )
    assert report is not None
    assert len(report.content["insights"]) == 1
    assert report.applied is False


async def test_apply_creates_a_new_version_and_revert_restores_the_previous(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id = await _project_with_video(factory)
    async with factory() as session:
        await seed_prompts(session)
        report = StrategyReport(
            project_id=project_id,
            kind="retention_insights",
            period="d7",
            content={
                "insights": [
                    {
                        "finding": "Queda de 27% na cena 2 logo após o gancho",
                        "evidence": ["cena 2: 0,82 → 0,55"],
                        "recommendation": "Abra a cena 2 com uma pergunta",
                        "prompt_instruction": "Comece a cena 2 com uma pergunta direta",
                    }
                ],
                "discarded": 0,
            },
            model="fake-model",
            applied=False,
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(report)
        await session.commit()
        report_id = report.id

    async with factory() as session:
        version = await insights.apply_insight(session, project_id, report_id, 0)
        await session.commit()
    assert version == 1
    async with factory() as session:
        active = await get_active_template(session, "script_long", project_id)
        assert active.scope_type == "project"
        assert "Comece a cena 2 com uma pergunta direta" in active.system_prompt
        with pytest.raises(DomainError) as info:
            await insights.apply_insight(session, project_id, report_id, 0)
        assert info.value.status == 409

    async with factory() as session:
        await insights.revert_insight(session, project_id, report_id)
        await session.commit()
    async with factory() as session:
        active = await get_active_template(session, "script_long", project_id)
        assert active.scope_type == "global"
        previous = await session.scalar(
            select(PromptTemplate).where(
                PromptTemplate.scope_type == "project",
                PromptTemplate.scope_id == project_id,
                PromptTemplate.kind == "script_long",
                PromptTemplate.version == 1,
            )
        )
        assert previous is not None
        assert previous.is_active is False

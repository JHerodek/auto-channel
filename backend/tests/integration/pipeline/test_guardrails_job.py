import uuid
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.production import Production
from autochannel.db.models.scene import Scene
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects
from autochannel.jobs.registry import JobContext
from autochannel.pipeline import guardrails

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "guardrails.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


async def test_claim_in_scene_three_gives_blocking_report_on_that_scene(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = await projects.create(
            session, {"name": "Canal", "slug": "canal", "niche": "Saúde e bem-estar"}
        )
        script_id = uuid.uuid4()
        production_id = uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="SCRIPT_REVIEW",
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()  # produção antes do roteiro (as FKs não têm relationship())
        session.add(
            Script(
                id=script_id,
                project_id=project.id,
                production_id=production_id,
                version=1,
                kind="long",
                content={
                    "hook": "Oi",
                    "summary": "Resumo",
                    "cta": "Tchau",
                    "disclaimer": "Não substitui um profissional.",
                },
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()  # o roteiro antes das cenas (as FKs não têm relationship())
        for position in range(4):
            text = (
                "Este chá cura sua ansiedade em poucos dias."
                if position == 3
                else "Uma narração neutra sobre rotina de sono."
            )
            session.add(
                Scene(
                    project_id=project.id,
                    script_id=script_id,
                    position=position,
                    section="body",
                    narration_text=text,
                    target_duration_s=30.0,
                    content_hash="x",
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
        await session.commit()
        project_id = project.id

    ctx = JobContext(uuid.uuid4(), "script.guardrails", "test", factory, project_id=project_id)
    result: dict[str, Any] | None = await guardrails.run_guardrails(
        ctx, {"script_id": str(script_id)}
    )

    assert result == {"severity": "blocking", "findings": 1}
    async with factory() as session:
        script = await session.get(Script, script_id)
    assert script is not None
    assert script.guardrail_report is not None
    finding = script.guardrail_report["findings"][0]
    assert finding["rule"] == "cure_claim"
    assert finding["scene_position"] == 3

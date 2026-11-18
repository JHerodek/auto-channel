"""Aprovações (F1-T26a): aprovar o roteiro grava uma linha com a versão aprovada."""

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import (
    NOW,
    engine,  # noqa: F401
)

from autochannel.db.models.approval import Approval
from autochannel.db.models.production import Production
from autochannel.db.models.script import Script
from autochannel.db.repositories import projects as project_repo
from autochannel.pipeline import productions as service
from autochannel.pipeline.approvals import APPROVAL_STAGES


async def _production_in_review(
    factory: async_sessionmaker[AsyncSession],
) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    async with factory() as session:
        project = await project_repo.create(session, {"name": "Canal", "slug": "canal"})
        production_id, script_id = uuid.uuid4(), uuid.uuid4()
        session.add(
            Production(
                id=production_id,
                project_id=project.id,
                working_title="Sono",
                status="SCRIPT_REVIEW",
                target_duration_s=480,
                current_script_id=script_id,
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.flush()
        session.add(
            Script(
                id=script_id,
                project_id=project.id,
                production_id=production_id,
                version=3,
                kind="long",
                content={},
                guardrail_report={"severity": "none", "findings": []},
                created_at=NOW,
                updated_at=NOW,
            )
        )
        await session.commit()
        return project.id, production_id, script_id


async def test_approving_the_script_records_the_approved_version(
    engine: AsyncEngine,  # noqa: F811
    tmp_path: Path,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    project_id, production_id, script_id = await _production_in_review(factory)

    async with factory() as session:
        await service.apply_event(
            session,
            project_id=project_id,
            production_id=production_id,
            event="approve_script",
            now=datetime(2026, 11, 18, 12, 0, tzinfo=UTC),
            actor_id="local",
        )
        await session.commit()

    async with factory() as session:
        rows = (await session.execute(select(Approval))).scalars().all()
    assert len(rows) == 1
    assert rows[0].stage == APPROVAL_STAGES["approve_script"]
    assert rows[0].snapshot["script_id"] == str(script_id)
    assert rows[0].snapshot["script_version"] == 3

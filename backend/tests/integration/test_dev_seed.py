import asyncio
import uuid
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.budget import Budget
from autochannel.db.models.usage_record import UsageRecord
from autochannel.dev_seed import SEED_SLUG, seed_dev
from tests.conftest import migrated_db_url

NOW = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


def test_refused_outside_dev_profile(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="DEPLOY_PROFILE=dev"):
        asyncio.run(seed_dev(migrated_db_url(tmp_path), "desktop", NOW))


def test_seed_creates_fake_project_budget_and_spend_once(tmp_path: Path) -> None:
    url = migrated_db_url(tmp_path)

    first = asyncio.run(seed_dev(url, "dev", NOW))
    second = asyncio.run(seed_dev(url, "dev", NOW))

    assert first == second
    asyncio.run(_check(url, first))


async def _check(url: str, project_id: uuid.UUID) -> None:
    engine = create_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            spend = (
                await session.execute(
                    select(func.sum(UsageRecord.cost_usd)).where(
                        UsageRecord.project_id == project_id,
                        UsageRecord.occurred_on >= date(2026, 11, 1),
                    )
                )
            ).scalar_one()
            budgets = (
                (await session.execute(select(Budget).where(Budget.project_id == project_id)))
                .scalars()
                .all()
            )
            from autochannel.db.repositories import projects

            project = await projects.get_by_slug(session, SEED_SLUG)
    finally:
        await engine.dispose()
    assert float(spend) == pytest.approx(4.10)
    assert len(budgets) == 1
    assert project is not None
    assert project.name.endswith("(FAKE)")

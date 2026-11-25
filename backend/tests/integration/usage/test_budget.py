import uuid
from collections.abc import AsyncIterator
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.budget import Budget
from autochannel.db.repositories import projects
from autochannel.usage import budget as budget_module
from autochannel.usage.budget import check_budget
from autochannel.usage.service import record_usage, spent_usd

NOV = date(2026, 11, 10)


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_file = tmp_path / "usage.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    db_engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


@pytest.fixture
async def project_id(engine: AsyncEngine) -> uuid.UUID:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        project = await projects.create(session, {"name": "Canal", "slug": "canal"})
        await session.commit()
        return project.id


async def _seed_veo_spend(session: AsyncSession, project_id: uuid.UUID) -> None:
    for cost, day in [("1.00", NOV), ("2.50", NOV), ("0.60", NOV)]:
        await record_usage(
            session,
            project_id=project_id,
            provider="veo",
            metric="api_calls",
            quantity=Decimal("1"),
            cost_usd=Decimal(cost),
            job_id=None,
            occurred_on=day,
        )
    await record_usage(
        session,
        project_id=project_id,
        provider="veo",
        metric="api_calls",
        quantity=Decimal("1"),
        cost_usd=Decimal("9.00"),
        job_id=None,
        occurred_on=date(2026, 10, 31),
    )


async def test_spent_sums_only_the_requested_month(
    engine: AsyncEngine, project_id: uuid.UUID
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await _seed_veo_spend(session, project_id)
        await session.commit()

    async with factory() as session:
        assert await spent_usd(session, project_id, "veo", NOV) == Decimal("4.1000")


async def _seed_budget(
    engine: AsyncEngine, project_id: uuid.UUID, on_exceed: str = "block_paid"
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        await _seed_veo_spend(session, project_id)
        session.add(
            Budget(
                project_id=project_id,
                provider="veo",
                limit_usd=Decimal("5.00"),
                alert_pct=80,
                on_exceed=on_exceed,
            )
        )
        await session.commit()


async def test_exceeding_the_cap_blocks_a_paid_operation(
    engine: AsyncEngine, project_id: uuid.UUID
) -> None:
    await _seed_budget(engine, project_id)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        decision = await check_budget(session, project_id, "veo", Decimal("1.00"), today=NOV)

    assert decision.allowed is False
    assert decision.alert is True
    assert decision.reason == "budget.exceeded"


async def test_within_cap_but_past_alert_only_alerts(
    engine: AsyncEngine, project_id: uuid.UUID
) -> None:
    await _seed_budget(engine, project_id)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        decision = await check_budget(session, project_id, "veo", Decimal("0.50"), today=NOV)

    assert decision.allowed is True
    assert decision.alert is True
    assert decision.reason is None


async def test_zero_cost_operation_is_always_allowed(
    engine: AsyncEngine, project_id: uuid.UUID
) -> None:
    await _seed_budget(engine, project_id)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        decision = await check_budget(session, project_id, "veo", Decimal("0"), today=NOV)

    assert decision.allowed is True


async def test_notify_only_never_blocks_but_alerts(
    engine: AsyncEngine, project_id: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_budget(engine, project_id, on_exceed="notify_only")
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async def wide_cap(*_args: object) -> Decimal:
        return Decimal(1000)  # o teto efetivo do Veo (Configurações) bloquearia; sai do caminho

    monkeypatch.setattr(budget_module, "effective_cap_usd", wide_cap)

    async with factory() as session:
        decision = await check_budget(session, project_id, "veo", Decimal("1.00"), today=NOV)

    assert decision.allowed is True
    assert decision.alert is True


async def test_paid_provider_without_an_effective_cap_is_refused(
    engine: AsyncEngine, project_id: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fail-closed: provedor pago sem teto efetivo não gasta."""

    async def no_cap(*_args: object) -> None:
        return None

    monkeypatch.setattr(budget_module, "effective_cap_usd", no_cap)
    factory = async_sessionmaker(engine, expire_on_commit=False)

    async with factory() as session:
        decision = await check_budget(session, project_id, "veo", Decimal("0.25"), today=NOV)

    assert decision.allowed is False
    assert decision.reason == "budget.no_cap"


async def test_the_project_cap_wins_over_the_global_one_at_check_time(
    engine: AsyncEngine, project_id: uuid.UUID
) -> None:
    from autochannel.settings.registry import Scope
    from autochannel.settings.service import SettingsService

    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        service = SettingsService(session)
        await service.put_layer(Scope.GLOBAL, None, "video_gen", {"veo": {"monthly_cap_usd": 100}})
        await service.put_layer(
            Scope.PROJECT, project_id, "video_gen", {"veo": {"monthly_cap_usd": 0.5}}
        )
        await session.commit()
    async with factory() as session:
        # o global mudou depois: não pode afrouxar o teto próprio do projeto
        await SettingsService(session).put_layer(
            Scope.GLOBAL, None, "video_gen", {"veo": {"monthly_cap_usd": 200}}
        )
        await session.commit()

    async with factory() as session:
        decision = await check_budget(session, project_id, "veo", Decimal("0.75"), today=NOV)

    assert decision.allowed is False
    assert decision.reason == "budget.exceeded"

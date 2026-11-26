# ruff: noqa: F811  (o fixture `engine` é reimportado de propósito)
"""Exclusão dos dados de analytics e receita ao desconectar (banco real, sem rede)."""

import uuid
from datetime import UTC, date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker
from tests.integration.pipeline.test_render_segments_job import engine  # noqa: F401

from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.db.models.publication import Publication
from autochannel.db.models.revenue_entry import RevenueEntry
from autochannel.db.models.social_account import SocialAccount
from autochannel.pipeline.youtube_account_data import PurgeResult, purge_account_data

NOW = datetime(2026, 12, 30, 12, 0, tzinfo=UTC)
DAY = date(2026, 12, 20)


def _account(project_id: uuid.UUID, label: str) -> SocialAccount:
    return SocialAccount(
        id=uuid.uuid4(),
        project_id=project_id,
        platform="youtube",
        external_account_id=f"UC-{label}",
        status="connected",
        connected_at=NOW,
        extra={},
        created_at=NOW,
        updated_at=NOW,
    )


def _production(project_id: uuid.UUID) -> Production:
    return Production(
        id=uuid.uuid4(),
        project_id=project_id,
        working_title="Sono",
        status="PUBLISHED",
        target_duration_s=6.0,
        created_at=NOW,
        updated_at=NOW,
    )


def _publication(
    project_id: uuid.UUID, production_id: uuid.UUID, account_id: uuid.UUID
) -> Publication:
    return Publication(
        id=uuid.uuid4(),
        project_id=project_id,
        production_id=production_id,
        social_account_id=account_id,
        format="long",
        status="uploaded",
        external_id=f"vid-{uuid.uuid4().hex[:6]}",
        published_at=NOW,
        use_native_schedule=True,
        created_at=NOW,
        updated_at=NOW,
    )


def _snapshot(project_id: uuid.UUID, publication_id: uuid.UUID) -> AnalyticsSnapshot:
    return AnalyticsSnapshot(
        id=uuid.uuid4(),
        project_id=project_id,
        publication_id=publication_id,
        captured_at=NOW,
        window="d7",
        created_at=NOW,
        updated_at=NOW,
    )


def _revenue(
    project_id: uuid.UUID,
    label: str,
    source: str,
    stream: str,
    publication_id: uuid.UUID | None = None,
) -> RevenueEntry:
    # `note` carrega o rótulo para o teste dizer quais linhas sobraram.
    return RevenueEntry(
        id=uuid.uuid4(),
        project_id=project_id,
        source=source,
        stream=stream,
        platform="youtube",
        publication_id=publication_id,
        occurred_on=DAY,
        amount=Decimal("1.00"),
        currency="USD",
        amount_usd=Decimal("1.00"),
        is_estimated=True,
        note=label,
        imported_at=NOW,
        created_at=NOW,
        updated_at=NOW,
    )


async def _seed(factory: async_sessionmaker[AsyncSession]) -> dict[str, uuid.UUID]:
    """Dois canais no mesmo projeto, cada um com uma publicação e dados próprios."""
    async with factory() as session:
        project = Project(
            id=uuid.uuid4(),
            name="Canal",
            slug=f"canal-{uuid.uuid4().hex[:6]}",
            language="pt-BR",
            timezone="America/Sao_Paulo",
            created_at=NOW,
            updated_at=NOW,
        )
        session.add(project)
        await session.flush()
        production_a, production_b = _production(project.id), _production(project.id)
        session.add_all([production_a, production_b])
        account_a, account_b = _account(project.id, "a"), _account(project.id, "b")
        session.add_all([account_a, account_b])
        await session.flush()
        pub_a = _publication(project.id, production_a.id, account_a.id)
        pub_b = _publication(project.id, production_b.id, account_b.id)
        session.add_all([pub_a, pub_b])
        await session.flush()
        session.add_all(
            [
                _snapshot(project.id, pub_a.id),
                _snapshot(project.id, pub_b.id),
                _revenue(project.id, "a-api", "youtube_api", "ads", pub_a.id),
                _revenue(project.id, "a-csv", "studio_csv", "ads", pub_a.id),
                _revenue(project.id, "a-manual", "manual", "ads", pub_a.id),
                _revenue(project.id, "b-api", "youtube_api", "ads", pub_b.id),
                _revenue(project.id, "canal-api", "youtube_api", "ads", None),
                _revenue(project.id, "canal-manual", "manual", "other", None),
            ]
        )
        await session.commit()
        return {"project": project.id, "a": account_a.id, "b": account_b.id}


async def _disconnect(
    factory: async_sessionmaker[AsyncSession], project_id: uuid.UUID, account_id: uuid.UUID
) -> PurgeResult:
    """Replica a ordem da rota: marca como desconectada, grava (flush) e só então apaga."""
    async with factory() as session:
        account = await session.get(SocialAccount, account_id)
        assert account is not None
        account.status = "disconnected"
        await session.flush()
        result = await purge_account_data(session, project_id=project_id, account_id=account_id)
        await session.commit()
    return result


async def _remaining_revenue(factory: async_sessionmaker[AsyncSession]) -> set[str]:
    async with factory() as session:
        return set(await session.scalars(select(RevenueEntry.note)))


async def _snapshot_owners(factory: async_sessionmaker[AsyncSession]) -> list[uuid.UUID]:
    async with factory() as session:
        return list(
            await session.scalars(
                select(Publication.social_account_id).join(
                    AnalyticsSnapshot, AnalyticsSnapshot.publication_id == Publication.id
                )
            )
        )


async def test_disconnect_removes_only_that_accounts_automatic_data(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory)

    first = await _disconnect(factory, ids["project"], ids["a"])

    # A desconexão de A apaga o analytics dela e as receitas automáticas das publicações dela.
    assert first == PurgeResult(snapshots=1, revenue_entries=2, channel_revenue_purged=False)
    # Lançamento manual e os dados de B (inclusive a receita do canal, que B ainda cobre) ficam.
    assert await _remaining_revenue(factory) == {"a-manual", "b-api", "canal-api", "canal-manual"}
    assert await _snapshot_owners(factory) == [ids["b"]]


async def test_last_account_also_clears_channel_revenue_but_not_manual(
    engine: AsyncEngine,
) -> None:
    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory)
    await _disconnect(factory, ids["project"], ids["a"])

    last = await _disconnect(factory, ids["project"], ids["b"])

    assert last == PurgeResult(snapshots=1, revenue_entries=2, channel_revenue_purged=True)
    assert await _remaining_revenue(factory) == {"a-manual", "canal-manual"}
    assert await _snapshot_owners(factory) == []


async def test_revocation_purge_keeps_user_imports_and_clears_api_reports(
    engine: AsyncEngine,
) -> None:
    from autochannel.db.models.strategy_report import StrategyReport

    factory = async_sessionmaker(engine, expire_on_commit=False)
    ids = await _seed(factory)
    async with factory() as session:
        own = await session.scalar(
            select(Publication.id).where(Publication.social_account_id == ids["a"])
        )
        other = await session.scalar(
            select(Publication.id).where(Publication.social_account_id == ids["b"])
        )
        for pub_id in (own, other):
            session.add(
                StrategyReport(
                    project_id=ids["project"],
                    kind="retention_insights",
                    period="d7",
                    content={"publication_id": str(pub_id)},
                )
            )
        session.add(
            StrategyReport(
                project_id=ids["project"], kind="monetization", period="2026-12-20", content={}
            )
        )
        await session.commit()

    async with factory() as session:
        account = await session.get(SocialAccount, ids["a"])
        assert account is not None
        account.status = "revoked"
        await session.flush()
        result = await purge_account_data(
            session,
            project_id=ids["project"],
            account_id=ids["a"],
            include_user_imports=False,
        )
        await session.commit()

    # `a-csv` (CSV do usuário) e `a-manual` ficam; só `a-api` sai.
    assert result.revenue_entries == 1
    assert {"a-csv", "a-manual"} <= await _remaining_revenue(factory)
    assert "a-api" not in await _remaining_revenue(factory)
    # Insight da publicação de A sai; o de B e a monetização (B ainda conectada) ficam.
    assert result.strategy_reports == 1
    async with factory() as session:
        kinds = sorted(await session.scalars(select(StrategyReport.kind)))
    assert kinds == ["monetization", "retention_insights"]

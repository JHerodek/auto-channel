"""Dados de teste FAKE para desenvolvimento (`autochannel seed-dev`). Só no perfil dev.

Cria um projeto e gastos/orçamentos fictícios, todos rotulados como FAKE, para exercitar
a tela de uso e o freio de orçamento. Não cria credenciais nem nada que pareça real.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.budget import Budget
from autochannel.db.repositories import projects
from autochannel.usage.service import record_usage

SEED_SLUG = "canal-fake"
SEED_NAME = "Canal de teste (FAKE)"
FAKE_SPEND = (Decimal("1.00"), Decimal("2.50"), Decimal("0.60"))


async def seed_fake_data(session: AsyncSession, today: date) -> uuid.UUID:
    """Idempotente: se o projeto FAKE já existe, só devolve o id dele."""
    existing = await projects.get_by_slug(session, SEED_SLUG)
    if existing is not None:
        return existing.id
    project = await projects.create(session, {"name": SEED_NAME, "slug": SEED_SLUG})
    session.add(
        Budget(project_id=project.id, provider="veo", limit_usd=Decimal("5.00"), alert_pct=80)
    )
    for index, cost in enumerate(FAKE_SPEND):
        await record_usage(
            session,
            project_id=project.id,
            provider="veo",
            metric="api_calls",
            quantity=Decimal("1"),
            cost_usd=cost,
            job_id=None,
            occurred_on=today.replace(day=min(index + 1, 28)),
        )
    await session.flush()
    return project.id


async def seed_dev(database_url: str, profile: str, now: datetime) -> uuid.UUID:
    """Recusa fora do perfil dev; caso contrário grava os dados FAKE."""
    if profile != "dev":
        raise RuntimeError("seed-dev só funciona com DEPLOY_PROFILE=dev")
    engine = create_engine(database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            project_id = await seed_fake_data(session, now.date())
            await session.commit()
        return project_id
    finally:
        await engine.dispose()

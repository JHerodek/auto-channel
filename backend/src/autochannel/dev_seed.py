"""Dados de teste FAKE para desenvolvimento (`autochannel seed-dev`). Só no perfil dev.

Cria um projeto FAKE com gastos e orçamento fictícios, para exercitar a tela de uso e o freio
de orçamento. Também grava chaves FAKE: cifradas como qualquer chave (`CredentialService`),
rotuladas como FAKE e com valores que não funcionam em nenhum serviço real. O projeto usa o
provedor `fake`. Nenhuma conta real é criada nem consultada.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.budget import Budget
from autochannel.db.repositories import projects
from autochannel.secrets.kek import KekProvider
from autochannel.secrets.service import CredentialService, ScopeRef
from autochannel.settings.registry import Scope
from autochannel.settings.service import SettingsService
from autochannel.usage.service import record_usage

SEED_SLUG = "canal-fake"
SEED_NAME = "Canal de teste (FAKE)"
FAKE_SPEND = (Decimal("1.00"), Decimal("2.50"), Decimal("0.60"))
FAKE_LABEL = "FAKE (dev)"
# Valores inventados e propositalmente inúteis: não são chaves de nenhum serviço.
FAKE_KEYS: dict[str, str] = {
    "gemini": "fake-gemini-key-0000-NAO-USAR",
    "openai_compat": "fake-openai-key-0000-NAO-USAR",
}


async def seed_fake_credentials(
    session: AsyncSession, project_id: uuid.UUID, kek: KekProvider
) -> int:
    """Grava as chaves FAKE do projeto, uma vez. Devolve quantas foram criadas."""
    vault = CredentialService(session, kek)
    scope = ScopeRef("project", project_id)
    existing = {view.provider for view in await vault.list_for(scope) if view.label == FAKE_LABEL}
    created = 0
    for provider, secret in FAKE_KEYS.items():
        if provider in existing:
            continue
        await vault.store(scope, provider, "api_key", FAKE_LABEL, secret)
        created += 1
    return created


async def seed_fake_data(
    session: AsyncSession, today: date, kek: KekProvider | None = None
) -> uuid.UUID:
    """Idempotente: se o projeto FAKE já existe, só completa o que falta e devolve o id dele."""
    existing = await projects.get_by_slug(session, SEED_SLUG)
    if existing is not None:
        project_id = existing.id
    else:
        project = await projects.create(session, {"name": SEED_NAME, "slug": SEED_SLUG})
        project_id = project.id
        session.add(
            Budget(project_id=project_id, provider="veo", limit_usd=Decimal("5.00"), alert_pct=80)
        )
        for index, cost in enumerate(FAKE_SPEND):
            await record_usage(
                session,
                project_id=project_id,
                provider="veo",
                metric="api_calls",
                quantity=Decimal("1"),
                cost_usd=cost,
                job_id=None,
                occurred_on=today.replace(day=min(index + 1, 28)),
            )
    await SettingsService(session).put_layer(
        Scope.PROJECT, project_id, "ai", {"provider": "fake", "model": "fake-model"}
    )
    if kek is not None:
        await seed_fake_credentials(session, project_id, kek)
    await session.flush()
    return project_id


async def seed_dev(
    database_url: str, profile: str, now: datetime, kek: KekProvider | None = None
) -> uuid.UUID:
    """Recusa fora do perfil dev; caso contrário grava os dados FAKE."""
    if profile != "dev":
        raise RuntimeError("seed-dev só funciona com DEPLOY_PROFILE=dev")
    engine = create_engine(database_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            project_id = await seed_fake_data(session, now.date(), kek)
            await session.commit()
        return project_id
    finally:
        await engine.dispose()

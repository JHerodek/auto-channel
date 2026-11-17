import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.models import credential as _credential_model  # noqa: F401
from autochannel.secrets.kek import StaticKekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

pytestmark = pytest.mark.asyncio

GLOBAL = ScopeRef("global", None)


@pytest.fixture
async def factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return async_sessionmaker(engine, expire_on_commit=False)


async def test_store_reveal_and_database_holds_no_plaintext(
    factory: async_sessionmaker[AsyncSession], engine: AsyncEngine
) -> None:
    kek = StaticKekProvider(os.urandom(32))
    async with factory() as session:
        view = await CredentialService(session, kek).store(
            GLOBAL, "gemini", "api_key", "Principal", "AIzaSy-test-key-abcdef-0000"
        )
        await session.commit()

    async with factory() as session:
        revealed = await CredentialService(session, kek).reveal(view.id)
    async with engine.connect() as conn:
        rows = (
            await conn.execute(text("SELECT encrypted_payload, encrypted_dek FROM credentials"))
        ).all()

    assert revealed == "AIzaSy-test-key-abcdef-0000"
    assert view.last4 == "0000"
    assert all(b"test-key" not in bytes(payload) + bytes(dek) for payload, dek in rows)


async def test_replace_updates_last4_and_secret(factory: async_sessionmaker[AsyncSession]) -> None:
    kek = StaticKekProvider(os.urandom(32))
    async with factory() as session:
        service = CredentialService(session, kek)
        view = await service.store(GLOBAL, "gemini", "api_key", "A", "old-secret-value-1111111")
        replaced = await service.replace(view.id, "new-secret-value-2222222")
        await session.commit()

    async with factory() as session:
        revealed = await CredentialService(session, kek).reveal(view.id)

    assert replaced.last4 == "2222"
    assert revealed == "new-secret-value-2222222"


async def test_short_secret_gets_masked_last4(factory: async_sessionmaker[AsyncSession]) -> None:
    kek = StaticKekProvider(os.urandom(32))
    async with factory() as session:
        view = await CredentialService(session, kek).store(GLOBAL, "x", "api_key", "x", "short")

    assert view.last4 == "****"

import asyncio
import uuid
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.social_account import SocialAccount
from autochannel.jobs.errors import PermanentError
from autochannel.publishers.youtube.auth import client_secret_payload
from autochannel.publishers.youtube.tokens import access_token_for
from autochannel.secrets.kek import StaticKekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

KEK = StaticKekProvider(b"k" * 32)
NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


def _seed(db_file: Path) -> uuid.UUID:
    """Projeto, cliente OAuth, refresh token no cofre e a conta conectada."""
    sync = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync)
    sync.dispose()

    async def run() -> uuid.UUID:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        async with maker() as session:
            from autochannel.db.repositories import projects

            project = await projects.create(session, {"name": "Canal", "slug": "canal"})
            vault = CredentialService(session, KEK)
            scope = ScopeRef("project", project.id)
            await vault.store(
                scope,
                "google_oauth_client",
                "oauth_client",
                "Cliente",
                client_secret_payload("cid.apps", "sec-0000"),
            )
            refresh = await vault.store(scope, "youtube", "oauth_token", "Canal", "rt-0000")
            account_id = uuid.uuid4()
            session.add(
                SocialAccount(
                    id=account_id,
                    project_id=project.id,
                    platform="youtube",
                    external_account_id="UC1",
                    display_name="Canal",
                    credential_id=refresh.id,
                    connected_at=NOW,
                    created_at=NOW,
                    updated_at=NOW,
                )
            )
            await session.commit()
        await engine.dispose()
        return account_id

    return asyncio.run(run())


def test_invalid_grant_marks_the_account_revoked(tmp_path: Path) -> None:
    db_file = tmp_path / "tokens.db"
    account_id = _seed(db_file)

    async def use_revoked() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        transport = httpx.MockTransport(
            lambda _r: httpx.Response(400, json={"error": "invalid_grant"})
        )
        async with maker() as session:
            account = await session.get(SocialAccount, account_id)
            assert account is not None
            with pytest.raises(PermanentError) as info:
                await access_token_for(session, KEK, account, transport=transport)
            assert info.value.code == "youtube.token_revoked"
            await session.commit()
        await engine.dispose()

    asyncio.run(use_revoked())
    sync = create_sync_engine(f"sqlite:///{db_file}")
    with sessionmaker(sync)() as session:
        status = session.execute(
            select(SocialAccount.status).where(SocialAccount.id == account_id)
        ).scalar_one()
    sync.dispose()
    assert status == "revoked"


def test_revocation_purges_the_api_data_of_the_account(tmp_path: Path) -> None:
    from decimal import Decimal

    from autochannel.db.models.revenue_entry import RevenueEntry

    db_file = tmp_path / "tokens.db"
    account_id = _seed(db_file)

    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        maker = async_sessionmaker(engine, expire_on_commit=False)
        transport = httpx.MockTransport(
            lambda _r: httpx.Response(400, json={"error": "invalid_grant"})
        )
        async with maker() as session:
            account = await session.get(SocialAccount, account_id)
            assert account is not None
            for source in ("youtube_api", "studio_csv", "manual"):
                session.add(
                    RevenueEntry(
                        project_id=account.project_id,
                        source=source,
                        stream="ads",
                        occurred_on=NOW.date(),
                        amount=Decimal("1"),
                        currency="USD",
                        amount_usd=Decimal("1"),
                        is_estimated=True,
                        imported_at=NOW,
                    )
                )
            await session.commit()
        async with maker() as session:
            account = await session.get(SocialAccount, account_id)
            assert account is not None
            with pytest.raises(PermanentError):
                await access_token_for(session, KEK, account, transport=transport)
            await session.commit()
        async with maker() as session:
            sources = set(await session.scalars(select(RevenueEntry.source)))
        await engine.dispose()
        assert sources == {"studio_csv", "manual"}

    asyncio.run(run())

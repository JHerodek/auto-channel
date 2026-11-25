# ruff: noqa: S105, S106  (valores inventados "test-…"; os nomes de campo contêm "token")
"""O refresh de token não segura o lock de escrita do SQLite durante o HTTP (F5-T28)."""

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import update
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.social_account import SocialAccount
from autochannel.publishers import meta_tokens
from autochannel.publishers.account_ref import ref_of
from autochannel.publishers.tiktok import tokens as tiktok_tokens
from autochannel.publishers.youtube.auth import client_secret_payload
from autochannel.publishers.youtube.tokens import access_token_for as youtube_token
from autochannel.secrets.kek import StaticKekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

KEK = StaticKekProvider(b"k" * 32)
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)


async def _engine(tmp_path: Path) -> AsyncEngine:
    db_file = tmp_path / "lock.db"
    sync = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync)
    sync.dispose()
    return create_engine(f"sqlite+aiosqlite:///{db_file}")


async def _account(
    factory: async_sessionmaker[AsyncSession],
    platform: str,
    *,
    client: tuple[str, str] | None,
    token_payload: str,
    extra: dict[str, object] | None = None,
) -> SocialAccount:
    from autochannel.db.repositories import projects

    async with factory() as session:
        project = await projects.create(
            session, {"name": "Canal", "slug": f"c-{uuid.uuid4().hex[:6]}"}
        )
        vault = CredentialService(session, KEK)
        scope = ScopeRef("project", project.id)
        if client is not None:
            await vault.store(scope, client[0], "oauth_client", "App", client[1])
        credential = await vault.store(scope, platform, "oauth_token", "Conta", token_payload)
        account = SocialAccount(
            project_id=project.id,
            platform=platform,
            external_account_id="1",
            credential_id=credential.id,
            connected_at=NOW,
            extra=extra or {},
        )
        session.add(account)
        await session.commit()
        return account


def _concurrent_writer(
    factory: async_sessionmaker[AsyncSession],
    account_id: uuid.UUID,
    waits: list[float],
    body: object,
) -> httpx.MockTransport:
    """O HTTP do refresh: durante ele, outro escritor (outro job, a API) grava no banco."""

    async def handler(request: httpx.Request) -> httpx.Response:
        started = time.monotonic()
        async with factory() as other:
            await other.execute(
                update(SocialAccount).where(SocialAccount.id == account_id).values(handle="x")
            )
            await other.commit()
        waits.append(time.monotonic() - started)
        return httpx.Response(200, json=body)

    return httpx.MockTransport(handler)


async def test_youtube_refresh_does_not_hold_the_write_lock(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    account = await _account(
        factory,
        "youtube",
        client=("google_oauth_client", client_secret_payload("cid.apps", "sec-0000")),
        token_payload="rt-0000",
    )
    waits: list[float] = []
    transport = _concurrent_writer(factory, account.id, waits, {"access_token": "test-access-0000"})

    token = await youtube_token(
        None, KEK, ref_of(account), transport=transport, session_factory=factory
    )

    await engine.dispose()
    assert token == "test-access-0000"
    assert waits[0] < 2.0  # com a trava presa, o `busy_timeout` (5 s) estouraria


async def test_the_session_mode_still_holds_the_lock_for_shared_callers(tmp_path: Path) -> None:
    """Contraste: quem passa a própria sessão mantém o comportamento clássico (e o seu lock)."""
    engine = await _engine(tmp_path)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    account = await _account(
        factory,
        "youtube",
        client=("google_oauth_client", client_secret_payload("cid.apps", "sec-0000")),
        token_payload="rt-0000",
    )
    transport = _concurrent_writer(factory, account.id, [], {"access_token": "test-access-0000"})

    async with factory() as held:
        with pytest.raises(OperationalError):  # database is locked: a sessão de quem chama manda
            await youtube_token(held, KEK, account, transport=transport)

    await engine.dispose()


async def test_tiktok_refresh_does_not_hold_the_write_lock_and_saves_the_rotated_token(
    tmp_path: Path,
) -> None:
    engine = await _engine(tmp_path)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    account = await _account(
        factory,
        "tiktok",
        client=(
            "tiktok_app",
            json.dumps({"client_key": "test-key-0000", "client_secret": "test-sec"}),
        ),
        token_payload="test-refresh-OLD",
    )
    waits: list[float] = []
    body = {
        "access_token": "test-access-0000",
        "refresh_token": "test-refresh-NEW",
        "expires_in": 7200,
    }
    transport = _concurrent_writer(factory, account.id, waits, body)

    token = await tiktok_tokens.access_token_for(
        None, KEK, ref_of(account), transport=transport, session_factory=factory
    )

    async with factory() as session:
        assert account.credential_id is not None
        saved = await CredentialService(session, KEK).reveal(account.credential_id)
    await engine.dispose()
    assert token == "test-access-0000"
    assert saved == "test-refresh-NEW"  # o refresh rotacionado foi gravado
    assert waits[0] < 2.0


async def test_instagram_renewal_does_not_hold_the_write_lock(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    payload = meta_tokens.dump_token_payload("test-ig-OLD", NOW + timedelta(days=3))
    account = await _account(
        factory,
        "instagram",
        client=None,
        token_payload=payload,
        extra={"login_type": "business_login_for_instagram"},
    )
    waits: list[float] = []
    body = {"access_token": "test-ig-NEW", "expires_in": 5184000}
    transport = _concurrent_writer(factory, account.id, waits, body)

    token = await meta_tokens.instagram_access_token(
        None, KEK, ref_of(account), now=NOW, transport=transport, session_factory=factory
    )

    async with factory() as session:
        assert account.credential_id is not None
        saved = await CredentialService(session, KEK).reveal(account.credential_id)
    await engine.dispose()
    assert token == "test-ig-NEW"
    assert json.loads(saved)["access_token"] == "test-ig-NEW"
    assert waits[0] < 2.0


async def test_revocation_without_a_caller_session_marks_the_account_in_a_short_one(
    tmp_path: Path,
) -> None:
    engine = await _engine(tmp_path)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    payload = meta_tokens.dump_token_payload("test-ig-OLD", NOW - timedelta(days=1))  # vencido
    account = await _account(
        factory,
        "instagram",
        client=None,
        token_payload=payload,
        extra={"login_type": "business_login_for_instagram"},
    )

    from autochannel.jobs.errors import PermanentError

    with pytest.raises(PermanentError) as info:
        await meta_tokens.instagram_access_token(
            None, KEK, ref_of(account), now=NOW, session_factory=factory
        )

    async with factory() as session:
        row = await session.get(SocialAccount, account.id)
    await engine.dispose()
    assert info.value.code == "instagram.token_revoked"
    assert row is not None
    assert row.status == "revoked"  # gravado pelo provedor, sem sessão de quem chama

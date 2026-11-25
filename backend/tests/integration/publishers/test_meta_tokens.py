# ruff: noqa: S105  (valores inventados "test-…"; os nomes de campo contêm "token")
"""Token do Instagram e do Facebook a partir do cofre (F5-T14), com a Meta simulada."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.social_account import SocialAccount
from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import PermanentError
from autochannel.publishers import meta_tokens
from autochannel.secrets.kek import StaticKekProvider
from autochannel.secrets.service import CredentialService, ScopeRef

KEK = StaticKekProvider(b"k" * 32)
NOW = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
IG_BUSINESS = "business_login_for_instagram"
FB_LOGIN = "facebook_login_for_business"


async def _engine(tmp_path: Path) -> AsyncEngine:
    db_file = tmp_path / "meta.db"
    sync = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync)
    sync.dispose()
    return create_engine(f"sqlite+aiosqlite:///{db_file}")


async def _account(
    session: AsyncSession,
    *,
    platform: str,
    payload: str | None,
    login_type: str = IG_BUSINESS,
    with_app: bool = False,
) -> SocialAccount:
    from autochannel.db.repositories import projects

    project = await projects.create(session, {"name": "Canal", "slug": f"c-{uuid.uuid4().hex[:6]}"})
    vault = CredentialService(session, KEK)
    scope = ScopeRef("project", project.id)
    if with_app:
        app = json.dumps({"app_id": "test-app-0000", "app_secret": "test-secret-0000"})
        await vault.store(scope, meta_tokens.APP_PROVIDER, "oauth_client", "App Meta", app)
    credential_id = None
    if payload is not None:
        credential = await vault.store(scope, platform, "oauth_token", "Conta", payload)
        credential_id = credential.id
    account = SocialAccount(
        project_id=project.id,
        platform=platform,
        external_account_id="1789",
        credential_id=credential_id,
        connected_at=NOW,
        extra={"login_type": login_type},
    )
    session.add(account)
    await session.commit()
    return account


def _meta(
    body: dict[str, Any], seen: list[httpx.Request], status: int = 200
) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handler)


async def test_instagram_token_far_from_expiry_is_used_as_is(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    payload = meta_tokens.dump_token_payload("test-ig-0000", NOW + timedelta(days=40))
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        account = await _account(session, platform="instagram", payload=payload)
        seen: list[httpx.Request] = []
        token = await meta_tokens.instagram_access_token(
            session, KEK, account, now=NOW, transport=_meta({}, seen)
        )
    await engine.dispose()
    assert token == "test-ig-0000"
    assert seen == []  # nenhuma chamada à Meta


async def test_instagram_token_near_expiry_is_renewed_and_saved(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    payload = meta_tokens.dump_token_payload("test-ig-OLD", NOW + timedelta(days=3))
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        account = await _account(session, platform="instagram", payload=payload)
        seen: list[httpx.Request] = []
        body = {"access_token": "test-ig-NEW", "expires_in": 5184000}
        token = await meta_tokens.instagram_access_token(
            session, KEK, account, now=NOW, transport=_meta(body, seen)
        )
        assert account.credential_id is not None
        saved = await CredentialService(session, KEK).reveal(account.credential_id)
    await engine.dispose()
    assert token == "test-ig-NEW"
    assert len(seen) == 1
    assert seen[0].url.host == "graph.instagram.com"
    assert json.loads(saved)["access_token"] == "test-ig-NEW"  # o novo substitui o antigo


async def test_instagram_facebook_login_needs_the_app_to_renew(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    payload = meta_tokens.dump_token_payload("test-ig-OLD", NOW + timedelta(days=3))
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        account = await _account(
            session, platform="instagram", payload=payload, login_type=FB_LOGIN
        )
        with pytest.raises(DomainError) as info:
            await meta_tokens.instagram_access_token(
                session, KEK, account, now=NOW, transport=_meta({}, [])
            )
    await engine.dispose()
    assert info.value.code == "meta.app_not_configured"


async def test_expired_instagram_token_marks_the_account_revoked(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    payload = meta_tokens.dump_token_payload("test-ig-OLD", NOW - timedelta(days=1))
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        account = await _account(session, platform="instagram", payload=payload)
        with pytest.raises(PermanentError) as info:
            await meta_tokens.instagram_access_token(session, KEK, account, now=NOW)
    await engine.dispose()
    assert info.value.code == "instagram.token_revoked"
    assert account.status == "revoked"


async def test_meta_rejecting_the_renewal_marks_the_account_revoked(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    payload = meta_tokens.dump_token_payload("test-ig-OLD", NOW + timedelta(days=3))
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        account = await _account(session, platform="instagram", payload=payload)
        rejected = _meta({"error": {"code": 190}}, [], status=400)
        with pytest.raises(PermanentError) as info:
            await meta_tokens.instagram_access_token(
                session, KEK, account, now=NOW, transport=rejected
            )
    await engine.dispose()
    assert info.value.code == "instagram.token_revoked"
    assert account.status == "revoked"


async def test_account_without_credential_asks_to_reconnect(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        account = await _account(session, platform="facebook", payload=None)
        with pytest.raises(PermanentError) as info:
            await meta_tokens.facebook_access_token(session, KEK, account)
    await engine.dispose()
    assert info.value.code == "facebook.no_credential"


async def test_facebook_page_token_is_read_from_the_vault(tmp_path: Path) -> None:
    engine = await _engine(tmp_path)
    payload = meta_tokens.dump_token_payload("test-page-0000", None)  # a Página não vence
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        account = await _account(session, platform="facebook", payload=payload)
        token = await meta_tokens.facebook_access_token(session, KEK, account)
    await engine.dispose()
    assert token == "test-page-0000"


def test_corrupt_payload_never_echoes_the_secret() -> None:
    with pytest.raises(PermanentError) as info:
        meta_tokens.parse_token_payload("not-json-test-secret", "facebook.token_invalid")
    assert "test-secret" not in str(info.value)

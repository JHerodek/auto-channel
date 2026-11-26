import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.credential import Credential
from autochannel.secrets.kek import StaticKekProvider
from autochannel.secrets.service import needs_reconnect, reactivate, verify_kek
from tests.conftest import LOCAL_BASE_URL

KEK_A = b"A" * 32
KEK_B = b"B" * 32


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    db_file = tmp_path / "kek.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    return f"sqlite+aiosqlite:///{db_file}"


def _client(db_url: str, kek: bytes, local_security: SecuritySettings) -> TestClient:
    app = create_app(
        local_security,
        engine=create_engine(db_url),
        kek_provider=StaticKekProvider(kek),
        run_worker=False,
    )
    test_client = TestClient(app, base_url=LOCAL_BASE_URL)
    test_client.cookies.set("ac_token", local_security.token)
    return test_client


def _store_two(db_url: str, local_security: SecuritySettings) -> list[str]:
    client = _client(db_url, KEK_A, local_security)
    with client:
        ids = [
            client.post(
                "/api/v1/credentials",
                json={"provider": "gemini", "kind": "api_key", "label": f"c{i}", "secret": "s"},
            ).json()["id"]
            for i in range(2)
        ]
    return ids


async def _with_session(db_url: str, action):  # type: ignore[no-untyped-def]
    engine = create_engine(db_url)
    try:
        factory = async_sessionmaker(engine, expire_on_commit=False)
        async with factory() as session:
            result = await action(session)
            await session.commit()
            return result
    finally:
        await engine.dispose()


def _statuses(db_url: str) -> list[str]:
    async def read(session):  # type: ignore[no-untyped-def]
        rows = (await session.execute(select(Credential.status))).scalars().all()
        return list(rows)

    return asyncio.run(_with_session(db_url, read))


def test_kek_mismatch_marks_all_invalid_and_deletes_nothing(
    db_url: str, local_security: SecuritySettings
) -> None:
    _store_two(db_url, local_security)

    mismatch = asyncio.run(_with_session(db_url, lambda s: verify_kek(s, StaticKekProvider(KEK_B))))

    assert mismatch is True
    assert _statuses(db_url) == ["invalid", "invalid"]
    audits = asyncio.run(
        _with_session(
            db_url,
            lambda s: s.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "credential.kek_mismatch")
            ),
        )
    )
    assert audits == 1


def test_correct_kek_does_not_reactivate_by_itself(
    db_url: str, local_security: SecuritySettings
) -> None:
    _store_two(db_url, local_security)
    asyncio.run(_with_session(db_url, lambda s: verify_kek(s, StaticKekProvider(KEK_B))))

    mismatch_again = asyncio.run(
        _with_session(db_url, lambda s: verify_kek(s, StaticKekProvider(KEK_A)))
    )

    assert mismatch_again is False
    assert _statuses(db_url) == ["invalid", "invalid"]


def test_explicit_revalidation_reactivates_one_credential(
    db_url: str, local_security: SecuritySettings
) -> None:
    _store_two(db_url, local_security)
    asyncio.run(_with_session(db_url, lambda s: verify_kek(s, StaticKekProvider(KEK_B))))

    async def revalidate(session):  # type: ignore[no-untyped-def]
        credential = (await session.execute(select(Credential).limit(1))).scalar_one()
        await reactivate(session, credential)

    asyncio.run(_with_session(db_url, revalidate))

    assert sorted(_statuses(db_url)) == ["active", "invalid"]


def test_status_endpoint_flags_reconnect(db_url: str, local_security: SecuritySettings) -> None:
    _store_two(db_url, local_security)
    asyncio.run(_with_session(db_url, lambda s: verify_kek(s, StaticKekProvider(KEK_B))))

    client = _client(db_url, KEK_B, local_security)
    with client:
        body = client.get("/api/v1/system/status").json()

    assert body["credentials_need_reconnect"] is True
    assert body["deploy_profile"] == "desktop"
    assert asyncio.run(_with_session(db_url, needs_reconnect)) is True


def test_without_credentials_nothing_happens(db_url: str) -> None:
    assert (
        asyncio.run(_with_session(db_url, lambda s: verify_kek(s, StaticKekProvider(KEK_B))))
        is False
    )

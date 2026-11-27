from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from autochannel.api.auth import service
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.session import AuthSession
from autochannel.db.models.user import User
from autochannel.domain.errors import DomainError

PASSWORD = "senha-forte-123"  # noqa: S105  (senha de teste, inventada)
T0 = datetime(2026, 11, 17, 12, 0, tzinfo=UTC)


@pytest.fixture
async def factory(tmp_path: Path) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    db_file = tmp_path / "auth.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    engine: AsyncEngine = create_engine(f"sqlite+aiosqlite:///{db_file}")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        session.add(User(singleton=True, name="Usuário local"))
        await session.commit()
    try:
        yield session_factory
    finally:
        await engine.dispose()


async def _count_sessions(factory: async_sessionmaker[AsyncSession]) -> int:
    async with factory() as session:
        return int(
            (await session.execute(select(func.count()).select_from(AuthSession))).scalar_one()
        )


async def _user(factory: async_sessionmaker[AsyncSession]) -> User:
    async with factory() as session:
        return (await session.execute(select(User).where(User.singleton.is_(True)))).scalar_one()


async def test_enable_returns_recovery_code_once_and_turns_login_on(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        code = await service.enable_login(session, PASSWORD)
        await session.commit()

    user = await _user(factory)
    assert code.count("-") == 3
    assert user.login_enabled is True
    assert user.password_hash is not None
    assert PASSWORD not in (user.password_hash or "")


async def test_wrong_password_is_401_and_correct_one_creates_session(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await service.enable_login(session, PASSWORD)
        await session.commit()

    async with factory() as session:
        with pytest.raises(DomainError) as info:
            await service.login(session, "senha-errada-99", T0)
    assert info.value.status == 401

    async with factory() as session:
        token = await service.login(session, PASSWORD, T0)
        await session.commit()
    assert len(token) >= 40
    assert await _count_sessions(factory) == 1


async def test_four_failures_lock_for_five_seconds_then_reset(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await service.enable_login(session, PASSWORD)
        await session.commit()

    for _ in range(4):
        async with factory() as session:
            with pytest.raises(DomainError) as info:
                await service.login(session, "errada-aaaa", T0)
            await session.commit()
        assert info.value.status == 401

    # Quinta tentativa dentro dos 5 s: bloqueada mesmo com a senha certa.
    async with factory() as session:
        with pytest.raises(DomainError) as blocked:
            await service.login(session, PASSWORD, T0 + timedelta(seconds=2))
    assert blocked.value.status == 429
    assert blocked.value.retry_after is not None

    # Passados os 5 s: sucesso e contador zerado.
    async with factory() as session:
        await service.login(session, PASSWORD, T0 + timedelta(seconds=6))
        await session.commit()
    user = await _user(factory)
    assert user.failed_attempts == 0
    assert user.locked_until is None


@pytest.mark.parametrize(
    ("failures", "seconds"),
    [(1, 0), (3, 0), (4, 5), (5, 10), (6, 20), (7, 40), (20, 900)],
)
def test_lock_schedule_doubles_and_caps_at_fifteen_minutes(failures: int, seconds: int) -> None:
    assert service.lock_seconds(failures) == seconds


async def test_recover_disables_login_and_revokes_sessions(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        code = await service.enable_login(session, PASSWORD)
        await session.commit()
    async with factory() as session:
        await service.login(session, PASSWORD, T0)
        await session.commit()

    async with factory() as session:
        await service.recover(session, code, T0)
        await session.commit()

    user = await _user(factory)
    assert user.login_enabled is False
    assert user.recovery_code_hash is None
    assert await _count_sessions(factory) == 0


async def test_disable_requires_password_and_clears_sessions(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await service.enable_login(session, PASSWORD)
        await session.commit()
    async with factory() as session:
        await service.login(session, PASSWORD, T0)
        await session.commit()

    async with factory() as session:
        with pytest.raises(DomainError):
            await service.disable_login(session, "senha-errada-99", T0)

    async with factory() as session:
        await service.disable_login(session, PASSWORD, T0)
        await session.commit()
    assert (await _user(factory)).login_enabled is False
    assert await _count_sessions(factory) == 0


async def test_password_protected_routes_share_the_lockout(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    """Quem tem sessão roubada não ganha tentativas ilimitadas em disable/change/recovery."""
    async with factory() as session:
        await service.enable_login(session, PASSWORD)
        await session.commit()

    for _ in range(4):
        async with factory() as session:
            with pytest.raises(DomainError):
                await service.disable_login(session, "errada-aaaa", T0)
            await session.commit()

    async with factory() as session:
        with pytest.raises(DomainError) as blocked:
            await service.disable_login(session, PASSWORD, T0 + timedelta(seconds=1))
    assert blocked.value.status == 429
    assert (await _user(factory)).login_enabled is True


async def test_change_password_revokes_every_session(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await service.enable_login(session, PASSWORD)
        await session.commit()
    async with factory() as session:
        await service.login(session, PASSWORD, T0)
        await service.login(session, PASSWORD, T0)
        await session.commit()
    assert await _count_sessions(factory) == 2

    async with factory() as session:
        await service.change_password(session, PASSWORD, "nova-senha-456", T0)
        await session.commit()

    assert await _count_sessions(factory) == 0


async def test_status_check_does_not_renew_idle_timer(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    async with factory() as session:
        await service.enable_login(session, PASSWORD)
        token = await service.login(session, PASSWORD, T0)
        await session.commit()

    async with factory() as session:
        ok = await service.is_authenticated(
            session, token, T0 + timedelta(minutes=5), 30, touch=False
        )
        await session.commit()
    assert ok is True

    async with factory() as session:
        row = (await session.execute(select(AuthSession))).scalar_one()
    assert row.last_seen_at.replace(tzinfo=UTC) == T0


async def test_unlock_clears_the_lockout_and_keeps_login_on(
    factory: async_sessionmaker[AsyncSession],
) -> None:
    """Saída local do bloqueio por tentativas: zera o contador sem desligar o login."""
    async with factory() as session:
        await service.enable_login(session, PASSWORD)
        await session.commit()
    for _ in range(4):
        async with factory() as session:
            with pytest.raises(DomainError):
                await service.login(session, "errada-aaaa", T0)
            await session.commit()

    async with factory() as session:
        await service.unlock_password_lock(session)
        await session.commit()
    user = await _user(factory)
    assert user.failed_attempts == 0
    assert user.locked_until is None
    assert user.login_enabled is True
    async with factory() as session:
        await service.login(session, PASSWORD, T0)
        await session.commit()

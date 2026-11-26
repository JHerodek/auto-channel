import asyncio
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from autochannel import cli
from autochannel.api.auth import service
from autochannel.db.engine import create_engine
from tests.conftest import migrated_db_url

PASSWORD = "senha-forte-123"  # noqa: S105  (senha de teste, inventada)


async def _enable_and_log_in(url: str) -> None:
    engine = create_engine(url)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with factory() as session:
            await service.enable_login(session, PASSWORD)
            await service.login(session, PASSWORD, datetime.now(UTC))
            await session.commit()
    finally:
        await engine.dispose()


class _FakeSettings:
    deploy_profile = "desktop"

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.deploy_profile = "desktop"


def test_reset_login_turns_login_off_and_clears_sessions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url = migrated_db_url(tmp_path)
    asyncio.run(_enable_and_log_in(url))
    monkeypatch.setattr(cli, "get_settings", lambda: _FakeSettings(url))

    assert cli.main(["reset-login"]) == 0

    assert capsys.readouterr().out.strip() == "Login desligado."
    with sqlite3.connect(tmp_path / "app.db") as conn:
        enabled: Any = conn.execute("SELECT login_enabled FROM users").fetchone()[0]
        sessions: Any = conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    assert bool(enabled) is False
    assert sessions == 0
    with sqlite3.connect(tmp_path / "app.db") as conn:
        audited = conn.execute("SELECT action, actor_type, actor_id FROM audit_logs").fetchall()
    assert audited == [("auth.reset_login", "system", "cli")]


def test_reset_login_is_refused_on_the_hybrid_profile(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    url = migrated_db_url(tmp_path)
    asyncio.run(_enable_and_log_in(url))

    class _HybridSettings(_FakeSettings):
        def __init__(self, database_url: str) -> None:
            super().__init__(database_url)
            # __init__ do pai grava "desktop" na instância: o perfil precisa ser definido aqui.
            self.deploy_profile = "hybrid"

    monkeypatch.setattr(cli, "get_settings", lambda: _HybridSettings(url))

    with pytest.raises(SystemExit) as refused:
        cli.main(["reset-login"])

    assert refused.value.code == 2
    assert "código de recuperação" in capsys.readouterr().err
    with sqlite3.connect(tmp_path / "app.db") as conn:
        enabled: Any = conn.execute("SELECT login_enabled FROM users").fetchone()[0]
    assert bool(enabled) is True

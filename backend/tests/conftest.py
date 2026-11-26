import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.ext.asyncio import AsyncEngine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings, build_security_settings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.user import User

LOCAL_BASE_URL = "http://127.0.0.1:8000"


def migrated_db_url(tmp_path: Path, name: str = "app.db") -> str:
    """SQLite com o schema e a linha única de `users` (a migração 0001 a insere em produção)."""
    db_file = tmp_path / name
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    with sync_engine.begin() as conn:
        conn.execute(
            sa.insert(User.__table__).values(  # type: ignore[arg-type]
                id=uuid.uuid4(),
                singleton=True,
                name="Usuário local",
                theme="system",
                locale="pt-BR",
                login_enabled=False,
                auto_lock_minutes=30,
                failed_attempts=0,
                help_seen=[],
                created_at=datetime(2026, 11, 17, 12, 0, tzinfo=UTC),
                updated_at=datetime(2026, 11, 17, 12, 0, tzinfo=UTC),
            )
        )
    sync_engine.dispose()
    return f"sqlite+aiosqlite:///{db_file}"


@pytest.fixture
async def engine(tmp_path: Path) -> AsyncIterator[AsyncEngine]:
    db_engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 't.db'}")
    try:
        yield db_engine
    finally:
        await db_engine.dispose()


@pytest.fixture
def local_security() -> SecuritySettings:
    return build_security_settings(8000)


@pytest.fixture
def local_client(local_security: SecuritySettings, tmp_path: Path) -> TestClient:
    """Cliente com Host local e o cookie do token da instância (ADR-012)."""
    app = create_app(
        local_security,
        engine=create_engine(migrated_db_url(tmp_path)),
        run_worker=False,
    )
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", local_security.token)
    return client


@pytest.fixture(autouse=True, scope="session")
def _no_real_aws_credentials() -> Iterator[None]:
    """Guarda da F6 (regra 1): nenhum teste usa credencial AWS real, nem perfil do usuário."""
    with pytest.MonkeyPatch.context() as mp:
        mp.setenv("AWS_ACCESS_KEY_ID", "testing")
        mp.setenv("AWS_SECRET_ACCESS_KEY", "testing")
        mp.setenv("AWS_SECURITY_TOKEN", "testing")
        mp.setenv("AWS_SESSION_TOKEN", "testing")
        mp.setenv("AWS_DEFAULT_REGION", "us-east-1")
        mp.delenv("AWS_PROFILE", raising=False)
        yield

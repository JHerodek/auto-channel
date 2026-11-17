from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings, build_security_settings
from autochannel.db.engine import create_engine

LOCAL_BASE_URL = "http://127.0.0.1:8000"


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
def local_client(local_security: SecuritySettings) -> TestClient:
    """Cliente com Host local e o cookie do token da instância (ADR-012)."""
    client = TestClient(create_app(local_security), base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", local_security.token)
    return client

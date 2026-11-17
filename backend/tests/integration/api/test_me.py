import uuid
from datetime import UTC, datetime
from pathlib import Path

import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.db.models.user import User
from tests.conftest import LOCAL_BASE_URL


def _client(tmp_path: Path, local_security: SecuritySettings) -> TestClient:
    db_file = tmp_path / "me.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    with sync_engine.begin() as conn:
        conn.execute(
            sa.insert(User.__table__).values(  # type: ignore[arg-type]
                id=uuid.uuid4(),
                singleton=True,
                name="Dono",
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
    app = create_app(
        local_security, engine=create_engine(f"sqlite+aiosqlite:///{db_file}"), run_worker=False
    )
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", local_security.token)
    return client


def test_patch_theme_is_reflected_by_get(tmp_path: Path, local_security: SecuritySettings) -> None:
    client = _client(tmp_path, local_security)

    patched = client.patch("/api/v1/me", json={"theme": "dark"})
    got = client.get("/api/v1/me")

    assert patched.status_code == 200
    assert got.json()["theme"] == "dark"


def test_invalid_theme_is_422(tmp_path: Path, local_security: SecuritySettings) -> None:
    client = _client(tmp_path, local_security)

    response = client.patch("/api/v1/me", json={"theme": "neon"})

    assert response.status_code == 422

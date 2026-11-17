from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL


@pytest.fixture
def api_client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    """App real com banco SQLite em arquivo temporário (schema criado a partir dos modelos)."""
    db_file = tmp_path / "api.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()

    app = create_app(
        local_security,
        engine=create_engine(f"sqlite+aiosqlite:///{db_file}"),
        run_worker=False,  # os testes de API não sobem o worker
        kek_provider=StaticKekProvider(b"k" * 32),
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        yield client

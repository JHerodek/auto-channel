from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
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
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        yield client


@pytest.fixture
def full_client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    """App completo: schema com a linha de `users` e KEK estática (cofre pronto para gravar)."""
    from autochannel.secrets.kek import StaticKekProvider
    from tests.conftest import migrated_db_url

    app = create_app(
        local_security,
        engine=create_engine(migrated_db_url(tmp_path, "full.db")),
        kek_provider=StaticKekProvider(b"k" * 32),
        run_worker=False,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", local_security.token)
        yield client

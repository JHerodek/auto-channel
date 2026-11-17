import uuid
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autochannel.config import get_settings
from autochannel.db.models.budget import Budget
from autochannel.db.models.project import Project
from autochannel.db.models.setting import Setting

BACKEND_DIR = Path(__file__).resolve().parents[3]


@pytest.fixture
def migrated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    """Banco criado pelas MIGRAÇÕES (não por `create_all`): os índices parciais vêm delas."""
    db_file = tmp_path / "partial.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db_file.as_posix()}")
    get_settings.cache_clear()
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    command.upgrade(cfg, "head")
    engine = create_sync_engine(f"sqlite:///{db_file}")
    session = Session(engine)
    yield session
    session.close()
    engine.dispose()
    get_settings.cache_clear()


def _project(session: Session) -> uuid.UUID:
    project = Project(name="Canal", slug=f"canal-{uuid.uuid4().hex[:6]}")
    session.add(project)
    session.flush()
    return project.id


def test_database_refuses_a_second_project_wide_budget(migrated: Session) -> None:
    project_id = _project(migrated)
    migrated.add(Budget(project_id=project_id, provider=None, limit_usd=Decimal("10")))
    migrated.flush()

    migrated.add(Budget(project_id=project_id, provider=None, limit_usd=Decimal("20")))
    with pytest.raises(IntegrityError):
        migrated.flush()


def test_per_provider_budgets_are_still_allowed(migrated: Session) -> None:
    project_id = _project(migrated)
    migrated.add(Budget(project_id=project_id, provider="veo", limit_usd=Decimal("5")))
    migrated.add(Budget(project_id=project_id, provider="gemini", limit_usd=Decimal("3")))
    migrated.add(Budget(project_id=project_id, provider=None, limit_usd=Decimal("10")))

    migrated.flush()  # não levanta


def test_database_refuses_a_second_global_settings_layer(migrated: Session) -> None:
    migrated.add(Setting(scope_type="global", scope_id=None, namespace="ai", value={}))
    migrated.flush()

    migrated.add(Setting(scope_type="global", scope_id=None, namespace="ai", value={}))
    with pytest.raises(IntegrityError):
        migrated.flush()

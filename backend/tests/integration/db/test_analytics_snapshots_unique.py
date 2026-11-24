import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autochannel.config import get_settings
from autochannel.db.models.analytics_snapshot import AnalyticsSnapshot
from autochannel.db.models.project import Project

BACKEND_DIR = Path(__file__).resolve().parents[3]
NOW = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)


@pytest.fixture
def migrated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Session]:
    """Banco criado pelas MIGRAÇÕES: o índice parcial de `analytics_snapshots` vem delas."""
    db_file = tmp_path / "analytics.db"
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


def _snapshot(project_id: uuid.UUID, publication_id: uuid.UUID, window: str) -> AnalyticsSnapshot:
    return AnalyticsSnapshot(
        project_id=project_id,
        publication_id=publication_id,
        captured_at=NOW,
        window=window,
    )


def test_fixed_window_is_unique_per_publication(migrated: Session) -> None:
    project = Project(name="Canal", slug=f"canal-{uuid.uuid4().hex[:6]}")
    migrated.add(project)
    migrated.flush()
    publication_id = uuid.uuid4()

    migrated.add(_snapshot(project.id, publication_id, "d7"))
    migrated.flush()
    migrated.add(_snapshot(project.id, publication_id, "d7"))
    with pytest.raises(IntegrityError):
        migrated.flush()


def test_different_fixed_windows_coexist(migrated: Session) -> None:
    project = Project(name="Canal", slug=f"canal-{uuid.uuid4().hex[:6]}")
    migrated.add(project)
    migrated.flush()
    publication_id = uuid.uuid4()

    for window in ("d1", "d7", "d28"):
        migrated.add(_snapshot(project.id, publication_id, window))
    migrated.flush()


def test_daily_windows_are_outside_the_unique_index(migrated: Session) -> None:
    project = Project(name="Canal", slug=f"canal-{uuid.uuid4().hex[:6]}")
    migrated.add(project)
    migrated.flush()
    publication_id = uuid.uuid4()

    migrated.add(_snapshot(project.id, publication_id, "daily"))
    migrated.add(_snapshot(project.id, publication_id, "daily"))
    migrated.flush()

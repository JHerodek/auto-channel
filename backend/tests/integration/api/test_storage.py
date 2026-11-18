"""Uso de disco e limpeza de cache pela API (F1-T28, passo 4)."""

import hashlib
import uuid
from datetime import timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.audit_log import AuditLog
from tests.integration.api.test_compliance import _project


def _seed_segment(api_client: TestClient, tmp_path: Path, project_id: str) -> Path:
    """Segmento de cache (regenerável) com arquivo real na raiz de storage do teste."""
    storage = tmp_path / "storage"
    storage.mkdir(exist_ok=True)
    key = "segments/cache.mp4"
    (storage / "segments").mkdir(exist_ok=True)
    (storage / key).write_bytes(b"y" * 250)
    api_client.app.state.storage_root = storage  # type: ignore[attr-defined]
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    now = utcnow() - timedelta(days=2)  # fora da carência de 24 h dos órfãos
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Asset(
                id=uuid.uuid4(),
                project_id=uuid.UUID(project_id),
                kind="segment",
                storage_key=key,
                mime="video/mp4",
                size_bytes=250,
                sha256=hashlib.sha256(key.encode()).hexdigest(),
                retention="ephemeral",
                created_at=now,
                updated_at=now,
            )
        )
    engine.dispose()
    return storage / key


def test_usage_reports_the_quota_state(api_client: TestClient) -> None:
    body = api_client.get("/api/v1/storage/usage").json()

    assert body["state"] == "ok"
    assert body["total_bytes"] == 0
    assert body["quota_bytes"] == 20 * 1024**3


def test_dry_run_previews_the_cache_without_deleting(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    file_path = _seed_segment(api_client, tmp_path, project_id)

    response = api_client.post("/api/v1/storage/actions/clean-cache?dry_run=true")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "dry_run": True,
        "deleted": 1,
        "bytes": 250,
        "reasons": {"cache de mídia regenerável": 1},
    }
    assert file_path.exists()


def test_clean_cache_deletes_the_file_and_is_audited(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    file_path = _seed_segment(api_client, tmp_path, project_id)

    response = api_client.post("/api/v1/storage/actions/clean-cache")

    assert response.status_code == 200, response.text
    assert response.json()["deleted"] == 1
    assert not file_path.exists()
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session:
        actions = session.scalars(select(AuditLog.action)).all()
        assets = session.scalars(select(Asset.id)).all()
    engine.dispose()
    assert "storage.clean_cache" in actions
    assert assets == []

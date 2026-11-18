import uuid
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.storage.assets import storage_key


def _project(client: TestClient, slug: str) -> str:
    response = client.post("/api/v1/projects", json={"name": slug.title(), "slug": slug})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _use_storage(client: TestClient, root: Path) -> None:
    """Aponta o storage da aplicação de teste para um diretório temporário."""
    app: Any = client.app
    app.state.storage_root = root


def _asset(tmp_path: Path, project_id: str, root: Path) -> str:
    """Insere um asset e o arquivo dele no storage de teste."""
    asset_id = uuid.uuid4()
    key = storage_key(uuid.UUID(project_id), "video", f"{asset_id.hex:0<64}"[:64], ".mp4")
    target = root / key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(bytes(range(256)) * 4)  # 1024 bytes
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Asset(
                id=asset_id,
                project_id=uuid.UUID(project_id),
                kind="video",
                storage_backend="local",
                storage_key=key,
                mime="video/mp4",
                size_bytes=1024,
                sha256=f"{asset_id.hex:0<64}"[:64],
                created_at=now,
                updated_at=now,
            )
        )
    engine.dispose()
    return str(asset_id)


def test_range_request_returns_partial_content(api_client: TestClient, tmp_path: Path) -> None:
    root = tmp_path / "storage"
    _use_storage(api_client, root)
    project_id = _project(api_client, "canal-a")
    asset_id = _asset(tmp_path, project_id, root)
    response = api_client.get(
        f"/api/v1/projects/{project_id}/assets/{asset_id}/content",
        headers={"Range": "bytes=0-99"},
    )
    assert response.status_code == 206, response.text
    assert len(response.content) == 100
    assert response.headers["content-type"].startswith("video/mp4")


def test_asset_of_another_project_is_404(api_client: TestClient, tmp_path: Path) -> None:
    root = tmp_path / "storage"
    _use_storage(api_client, root)
    owner = _project(api_client, "dona")
    intruder = _project(api_client, "intrusa")
    asset_id = _asset(tmp_path, owner, root)
    response = api_client.get(f"/api/v1/projects/{intruder}/assets/{asset_id}/content")
    assert response.status_code == 404
    assert response.json()["code"] == "asset.not_found"

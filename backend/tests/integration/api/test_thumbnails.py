import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.production import Production
from autochannel.db.models.thumbnail import Thumbnail


def _seed(client: TestClient, tmp_path: Path) -> tuple[str, str, list[str]]:
    response = client.post("/api/v1/projects", json={"name": "Canal", "slug": "canal"})
    project = uuid.UUID(response.json()["id"])
    production_id = uuid.uuid4()
    thumb_ids = [uuid.uuid4() for _ in range(3)]
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    now = utcnow()
    with sessionmaker(engine)() as session, session.begin():
        session.add(
            Production(
                id=production_id,
                project_id=project,
                working_title="Sono",
                status="REVIEW",
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        for index, thumb_id in enumerate(thumb_ids):
            asset_id = uuid.uuid4()
            session.add(
                Asset(
                    id=asset_id,
                    project_id=project,
                    kind="thumbnail",
                    storage_key=f"k/{index}.jpg",
                    mime="image/jpeg",
                    size_bytes=1,
                    sha256=f"{index}" * 64,
                    created_at=now,
                    updated_at=now,
                )
            )
            session.flush()
            session.add(
                Thumbnail(
                    id=thumb_id,
                    project_id=project,
                    production_id=production_id,
                    variant_index=index,
                    text=f"t{index}",
                    asset_id=asset_id,
                    is_selected=index == 0,
                    layout="text_left",
                    created_at=now,
                    updated_at=now,
                )
            )
    engine.dispose()
    return str(response.json()["id"]), str(production_id), [str(t) for t in thumb_ids]


def test_selecting_another_variant_moves_the_selection(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id, production_id, thumbs = _seed(api_client, tmp_path)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"
    listed = api_client.get(f"{base}/thumbnails").json()
    assert [t["is_selected"] for t in listed] == [True, False, False]

    chosen = api_client.post(f"{base}/thumbnails/{thumbs[2]}/actions/select")
    assert chosen.status_code == 200, chosen.text
    after = api_client.get(f"{base}/thumbnails").json()
    assert [t["is_selected"] for t in after] == [False, False, True]


def test_selecting_a_thumbnail_of_another_production_is_404(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id, _production_id, thumbs = _seed(api_client, tmp_path)
    other = str(uuid.uuid4())
    response = api_client.post(
        f"/api/v1/projects/{project_id}/productions/{other}/thumbnails/{thumbs[0]}/actions/select"
    )
    assert response.status_code == 404

"""Exportação para publicação manual (F1-T25): ação, job e leitura do pacote pela API."""

import asyncio
import uuid
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.db.models.job import Job
from autochannel.db.models.render import Render
from autochannel.db.models.thumbnail import Thumbnail
from autochannel.jobs.registry import JobContext
from autochannel.pipeline.export import export_package
from tests.integration.api.test_compliance import _project, _seed_review

ANSWERS = {
    "synthetic_content": False,
    "synthetic_reviewed": True,
    "made_for_kids": False,
    "kids_reviewed": True,
}


def _seed_media(tmp_path: Path, project_id: str, production_id: str) -> None:
    """Render pronto e thumbnail escolhida, com arquivos reais em `storage/`."""
    storage = tmp_path / "storage"
    (storage / "renders").mkdir(parents=True, exist_ok=True)
    (storage / "thumbs").mkdir(parents=True, exist_ok=True)
    (storage / "renders" / "out.mp4").write_bytes(b"video-bytes")
    (storage / "thumbs" / "t.jpg").write_bytes(b"jpeg-bytes")
    project = uuid.UUID(project_id)
    production = uuid.UUID(production_id)
    now = utcnow()
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}")
    with sessionmaker(engine)() as session, session.begin():
        video = Asset(
            id=uuid.uuid4(),
            project_id=project,
            kind="render",
            storage_key="renders/out.mp4",
            mime="video/mp4",
            size_bytes=11,
            sha256="0" * 64,
            duration_s=4.7,
            retention="until_published",
            created_at=now,
            updated_at=now,
        )
        thumb_asset = Asset(
            id=uuid.uuid4(),
            project_id=project,
            kind="thumbnail",
            storage_key="thumbs/t.jpg",
            mime="image/jpeg",
            size_bytes=10,
            sha256="1" * 64,
            retention="until_published",
            created_at=now,
            updated_at=now,
        )
        session.add_all([video, thumb_asset])
        session.flush()
        session.add(
            Render(
                id=uuid.uuid4(),
                project_id=project,
                production_id=production,
                variant="long_16x9",
                version=1,
                timeline={},
                timeline_hash="0" * 64,
                status="done",
                output_asset_id=video.id,
                created_at=now,
                updated_at=now,
            )
        )
        session.add(
            Thumbnail(
                id=uuid.uuid4(),
                project_id=project,
                production_id=production,
                variant_index=0,
                asset_id=thumb_asset.id,
                is_selected=True,
                created_at=now,
                updated_at=now,
            )
        )
    engine.dispose()


def test_export_action_then_package_is_readable(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    _seed_media(tmp_path, project_id, production_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"
    assert api_client.put(f"{base}/compliance/answers", json=ANSWERS).status_code == 200

    assert api_client.get(f"{base}/export").status_code == 404  # ainda sem pacote

    action = api_client.post(f"{base}/actions/export")
    assert action.status_code == 200, action.text
    assert action.json()["status"] == "EXPORTED"

    # Executa o job como o worker faria, e marca o resultado como concluído.
    asyncio.run(_run_export_job(tmp_path, project_id))

    package = api_client.get(f"{base}/export")
    assert package.status_code == 200, package.text
    body = package.json()
    assert body["files"] == ["video.mp4", "thumbnail.jpg", "metadados.txt"]
    folder = Path(body["path"])
    assert folder.is_dir()
    assert (folder / "video.mp4").read_bytes() == b"video-bytes"
    assert (folder / "thumbnail.jpg").read_bytes() == b"jpeg-bytes"
    assert "Como dormir melhor" in (folder / "metadados.txt").read_text(encoding="utf-8")


async def _run_export_job(tmp_path: Path, project_id: str) -> None:
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'api.db'}")
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        job = (
            (
                await session.execute(
                    select(Job).where(Job.type == "export.package").order_by(Job.created_at.desc())
                )
            )
            .scalars()
            .first()
        )
        assert job is not None
        job_id, payload = job.id, dict(job.payload)
    ctx = JobContext(
        job_id,
        "export.package",
        "test",
        factory,
        project_id=uuid.UUID(project_id),
        storage_root=tmp_path / "storage",
    )
    result = await export_package(ctx, payload)
    async with factory() as session:
        await session.execute(
            update(Job)
            .where(Job.id == job_id)
            .values(status="succeeded", finished_at=utcnow(), result=result)
        )
        await session.commit()
    await engine.dispose()


def test_export_without_compliance_answers_is_refused(
    api_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(api_client)
    production_id = _seed_review(tmp_path, project_id)
    base = f"/api/v1/projects/{project_id}/productions/{production_id}"

    refused = api_client.post(f"{base}/actions/export")

    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "compliance.blocking"
    assert api_client.get(base).json()["status"] == "REVIEW"

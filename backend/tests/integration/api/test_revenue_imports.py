"""Importação do CSV do Studio pela API (F4-T11, passo 5): banco real, sem rede."""

import asyncio
import uuid
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.audit_log import AuditLog
from autochannel.db.models.revenue_entry import RevenueEntry
from tests.integration.pipeline.test_analytics_collect import _seed as _seed_publication

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
IMPORT_CSV = "/api/v1/projects/{project_id}/revenue/imports"


def _csv(name: str) -> bytes:
    return (FIXTURES / name).read_bytes()


def _project(client: TestClient, name: str) -> str:
    response = client.post("/api/v1/projects", json={"name": name})
    assert response.status_code == 201, response.text
    return str(response.json()["id"])


def _upload(
    client: TestClient,
    project_id: str,
    raw: bytes,
    *,
    filename: str = "studio.csv",
    content_type: str = "text/csv",
    dry_run: bool = False,
) -> Any:
    url = IMPORT_CSV.format(project_id=project_id)
    params = {"dry_run": "true"} if dry_run else {}
    return client.post(url, files={"file": (filename, raw, content_type)}, params=params)


def _run_db(db_file: Path, work: Any) -> Any:
    async def run() -> Any:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with factory() as session:
                return await work(session)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _seed_publication_in(db_file: Path, published_at: datetime) -> tuple[uuid.UUID, uuid.UUID]:
    async def run() -> tuple[uuid.UUID, uuid.UUID]:
        engine = create_engine(f"sqlite+aiosqlite:///{db_file}")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            return await _seed_publication(factory, published_at)
        finally:
            await engine.dispose()

    return asyncio.run(run())


def _api_entry_on(session: AsyncSession, project_id: uuid.UUID, day: date) -> None:
    session.add(
        RevenueEntry(
            project_id=project_id,
            source="youtube_api",
            stream="ads",
            occurred_on=day,
            amount=Decimal("0.9000"),
            currency="USD",
            amount_usd=Decimal("0.9000"),
            is_estimated=True,
            note="",
            imported_at=NOW,
            created_at=NOW,
            updated_at=NOW,
        )
    )


def test_import_then_reimport_is_unchanged(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Receita Reimport")
    first = _upload(api_client, project_id, _csv("studio_revenue_ptbr.csv"))
    assert first.status_code == 200, first.text
    assert first.json()["rows"] == 2
    assert first.json()["inserted"] == 2
    second = _upload(api_client, project_id, _csv("studio_revenue_ptbr.csv"))
    assert second.status_code == 200, second.text
    assert second.json()["inserted"] == 0
    assert second.json()["unchanged"] == 2


def test_dry_run_reports_counts_without_writing(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Previa")
    preview = _upload(api_client, project_id, _csv("studio_revenue_en.csv"), dry_run=True)
    assert preview.status_code == 200, preview.text
    assert preview.json()["inserted"] == 1
    again = _upload(api_client, project_id, _csv("studio_revenue_en.csv"), dry_run=True)
    assert again.json()["inserted"] == 1  # a prévia não gravou nada
    real = _upload(api_client, project_id, _csv("studio_revenue_en.csv"))
    assert real.json()["inserted"] == 1


def test_semicolon_regional_file_is_imported(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Regional")
    response = _upload(api_client, project_id, _csv("studio_revenue_ptbr_semicolon.csv"))
    assert response.status_code == 200, response.text
    assert response.json()["rows"] == 2


def test_file_over_5_mb_is_413(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Grande")
    raw = b"Data,Receita estimada (USD)\n" + b"x" * (6 * 1024 * 1024)
    response = _upload(api_client, project_id, raw)
    assert response.status_code == 413
    assert "import.file_too_large" in response.text


def test_non_csv_file_is_422(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Tipo")
    response = _upload(
        api_client,
        project_id,
        b"MZ\x00\x00",
        filename="programa.exe",
        content_type="application/octet-stream",
    )
    assert response.status_code == 422
    assert "import.invalid_file_type" in response.text


def test_csv_without_required_columns_is_422_in_portuguese(api_client: TestClient) -> None:
    project_id = _project(api_client, "Canal Sem Colunas")
    response = _upload(api_client, project_id, b"Dia,Views\n2026-12-07,10\n")
    assert response.status_code == 422
    assert "obrigatórias" in response.text


def test_video_rows_link_to_seeded_publication(api_client: TestClient, tmp_path: Path) -> None:
    project_id, _publication_id = _seed_publication_in(
        tmp_path / "api.db", datetime(2026, 12, 1, tzinfo=UTC)
    )
    raw = (
        "ID do vídeo,Título do vídeo,Data,Receita estimada (USD),"
        "Receita estimada de anúncios (USD)\n"
        "vid-0001,Sono,2026-12-07,1.00,0.40\n"
        "vid-9999,Sem dono,2026-12-07,2.00,0.10\n"
    ).encode()
    response = _upload(api_client, str(project_id), raw)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["inserted"] == 1
    assert any("vid-9999" in warning or "Sem dono" in warning for warning in body["warnings"])


def test_warns_when_api_already_has_the_same_day(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "Canal Com API")

    async def seed(session: AsyncSession) -> None:
        _api_entry_on(session, uuid.UUID(project_id), date(2026, 12, 7))
        await session.commit()

    _run_db(tmp_path / "api.db", seed)
    response = _upload(api_client, project_id, _csv("studio_revenue_ptbr.csv"))
    assert response.status_code == 200, response.text
    assert any("já têm dado da API" in warning for warning in response.json()["warnings"])


def test_audit_row_is_written_only_on_real_import(api_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(api_client, "Canal Auditoria")
    _upload(api_client, project_id, _csv("studio_revenue_en.csv"), dry_run=True)

    async def count_audit(session: AsyncSession) -> int:
        return int(
            await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(AuditLog.action == "revenue.import")
            )
            or 0
        )

    assert _run_db(tmp_path / "api.db", count_audit) == 0
    _upload(api_client, project_id, _csv("studio_revenue_en.csv"))
    assert _run_db(tmp_path / "api.db", count_audit) == 1

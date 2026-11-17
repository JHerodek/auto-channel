import base64
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, OperationalError

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.engine import create_engine
from tests.conftest import LOCAL_BASE_URL, migrated_db_url


@pytest.fixture
def client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    app = create_app(
        local_security, engine=create_engine(migrated_db_url(tmp_path)), run_worker=False
    )

    @app.get("/boom/unexpected")
    async def _unexpected() -> None:
        raise RuntimeError("detalhe interno que não pode vazar")

    @app.get("/boom/locked")
    async def _locked() -> None:
        raise OperationalError("SELECT 1", {}, Exception("database is locked"))

    @app.get("/boom/conflict")
    async def _conflict() -> None:
        raise IntegrityError("INSERT", {}, Exception("UNIQUE constraint failed"))

    with TestClient(app, base_url=LOCAL_BASE_URL, raise_server_exceptions=False) as test_client:
        test_client.cookies.set("ac_token", local_security.token)
        yield test_client


def _cursor(values: list[object]) -> str:
    return base64.urlsafe_b64encode(json.dumps(values).encode()).decode().rstrip("=")


@pytest.mark.parametrize("path", ["/api/v1/projects", "/api/v1/jobs", "/api/v1/audit-logs"])
@pytest.mark.parametrize("values", [["x"], ["nao-e-data", "nao-e-uuid"], [1, 2, 3]])
def test_semantically_wrong_cursor_is_a_400_not_a_500(
    client: TestClient, path: str, values: list[object]
) -> None:
    response = client.get(path, params={"cursor": _cursor(values)})

    assert response.status_code == 400
    assert response.json()["code"] == "pagination.invalid_cursor"


def test_patching_a_slug_already_taken_is_a_409(client: TestClient) -> None:
    first = client.post("/api/v1/projects", json={"name": "Canal Alfa"}).json()
    second = client.post("/api/v1/projects", json={"name": "Canal Beta"}).json()

    response = client.patch(f"/api/v1/projects/{second['id']}", json={"slug": first["slug"]})

    assert response.status_code == 409
    assert response.json()["code"] == "project.slug_taken"


def test_unexpected_error_is_problem_json_without_internal_detail(client: TestClient) -> None:
    response = client.get("/boom/unexpected")

    assert response.status_code == 500
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["code"] == "internal.error"
    assert "detalhe interno" not in response.text
    assert response.headers["x-content-type-options"] == "nosniff"


def test_database_locked_is_a_503_with_retry_after(client: TestClient) -> None:
    response = client.get("/boom/locked")

    assert response.status_code == 503
    assert response.headers["retry-after"] == "1"
    assert response.json()["code"] == "db.unavailable"


def test_integrity_error_is_a_409_conflict(client: TestClient) -> None:
    response = client.get("/boom/conflict")

    assert response.status_code == 409
    assert response.json()["code"] == "db.conflict"

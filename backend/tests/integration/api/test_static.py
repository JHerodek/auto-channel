"""SPA servida pelo backend no desktop (F2-T04, ARQUITETURA §6)."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.api.static import is_safe_spa_path
from autochannel.config import Settings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from tests.conftest import LOCAL_BASE_URL

INDEX = "<!doctype html><title>Auto-Channel</title><div id=root></div>"
SPA_CSP = (
    "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; "
    "style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; "
    "base-uri 'none'; form-action 'self'"
)


@pytest.fixture
def static_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "spa"
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(INDEX, encoding="utf-8")
    (folder / "assets" / "app.js").write_text("console.log('ok')", encoding="utf-8")
    (folder / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    (tmp_path / "segredo.txt").write_text("fora da pasta da SPA", encoding="utf-8")
    return folder


def _client(
    tmp_path: Path, security: SecuritySettings, static: Path | None
) -> Iterator[TestClient]:
    db_file = tmp_path / "static.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    settings = Settings.model_validate({"AUTOCHANNEL_STATIC_DIR": str(static) if static else ""})
    app = create_app(
        security,
        engine=create_engine(f"sqlite+aiosqlite:///{db_file}"),
        run_worker=False,
        settings=settings,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", security.token)
        yield client


@pytest.fixture
def spa_client(
    tmp_path: Path, local_security: SecuritySettings, static_dir: Path
) -> Iterator[TestClient]:
    yield from _client(tmp_path, local_security, static_dir)


@pytest.fixture
def plain_client(tmp_path: Path, local_security: SecuritySettings) -> Iterator[TestClient]:
    yield from _client(tmp_path, local_security, None)


def test_a_spa_route_gets_index_html(spa_client: TestClient) -> None:
    response = spa_client.get("/projects")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert "Auto-Channel" in response.text


def test_the_root_gets_index_html(spa_client: TestClient) -> None:
    assert spa_client.get("/").text == INDEX


def test_an_unknown_api_path_is_a_json_404_not_the_index(spa_client: TestClient) -> None:
    response = spa_client.get("/api/v1/inexistente")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert "<!doctype" not in response.text


def test_the_api_keeps_working_with_the_spa_mounted(spa_client: TestClient) -> None:
    assert spa_client.get("/api/v1/system/version").status_code == 200
    assert spa_client.get("/healthz").json()["status"] == "ok"


def test_assets_are_served_from_the_build_folder(spa_client: TestClient) -> None:
    response = spa_client.get("/assets/app.js")

    assert response.status_code == 200
    assert "console.log" in response.text


def test_a_root_file_of_the_build_is_served(spa_client: TestClient) -> None:
    response = spa_client.get("/favicon.svg")

    assert response.status_code == 200
    assert response.text == "<svg/>"


def test_spa_responses_carry_the_spa_csp(spa_client: TestClient) -> None:
    response = spa_client.get("/projects")

    assert response.headers["content-security-policy"] == SPA_CSP
    assert response.headers["x-content-type-options"] == "nosniff"


def test_api_responses_keep_the_strict_csp(spa_client: TestClient) -> None:
    response = spa_client.get("/api/v1/system/version")

    assert (
        response.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"
    )


@pytest.mark.parametrize(
    "path",
    ["/..%2fsegredo.txt", "/%2e%2e/segredo.txt", "/assets/..%2f..%2fsegredo.txt"],
)
def test_path_traversal_never_reaches_files_outside_the_build(
    spa_client: TestClient, path: str
) -> None:
    response = spa_client.get(path)

    assert "fora da pasta da SPA" not in response.text


def test_the_spa_still_requires_the_instance_token(
    spa_client: TestClient, local_security: SecuritySettings
) -> None:
    spa_client.cookies.clear()

    response = spa_client.get("/projects")

    assert response.status_code == 401


def test_without_a_static_dir_nothing_is_served(plain_client: TestClient) -> None:
    response = plain_client.get("/projects")

    assert response.status_code == 404


@pytest.mark.parametrize(
    "path",
    [
        "//evil/share/x",  # UNC: no Windows vira \\evil\share\x e dispara uma conexão SMB
        "\\\\evil\\share\\x",
        "C:/Windows/win.ini",  # letra de unidade: caminho absoluto no Windows
        "c:\\windows\\win.ini",
        "/etc/passwd",
        "\\windows\\win.ini",
        "../segredo.txt",
        "assets/../../segredo.txt",
        "assets\\..\\..\\segredo.txt",
        "favicon.svg::$DATA",  # fluxo alternativo de dados do NTFS
        "nome\x00.svg",
    ],
)
def test_unsafe_paths_are_rejected_before_touching_the_disk(path: str) -> None:
    assert is_safe_spa_path(path) is False


@pytest.mark.parametrize(
    "path",
    ["", "projects", "projects/abc/studio", "favicon.svg", "assets/app.js", "a-b_c/d.e"],
)
def test_normal_spa_paths_are_safe(path: str) -> None:
    assert is_safe_spa_path(path) is True


@pytest.mark.parametrize("path", ["//evil/share/x", "%5C%5Cevil%5Cshare%5Cx", "C:/Windows/win.ini"])
def test_unc_and_drive_requests_fall_back_to_the_index(spa_client: TestClient, path: str) -> None:
    response = spa_client.get(f"/{path}")

    assert response.status_code == 200
    assert response.text == INDEX


def test_a_post_to_an_unknown_api_path_is_a_404_not_a_405(spa_client: TestClient) -> None:
    response = spa_client.post("/api/v1/inexistente", json={})

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


def test_api_without_a_trailing_slash_is_not_the_index(spa_client: TestClient) -> None:
    response = spa_client.get("/api")

    assert response.status_code == 404
    assert "<!doctype" not in response.text


def test_the_spa_csp_blocks_base_tag_and_foreign_form_posts(spa_client: TestClient) -> None:
    csp = spa_client.get("/projects").headers["content-security-policy"]

    assert "base-uri 'none'" in csp
    assert "form-action 'self'" in csp

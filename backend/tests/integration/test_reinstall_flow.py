"""Reinstalar sobre dados mantidos (F2-T14, passo 2): a migração preserva as linhas e o app
abre com o onboarding completo, sem refazer a configuração."""

import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.db.engine import create_engine
from autochannel.db.migrate import resource_path, upgrade_to_head
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL

KEK = b"R" * 32


def _alembic(url: str) -> Config:
    cfg = Config(str(resource_path("alembic.ini")))
    cfg.set_main_option("script_location", str(resource_path("migrations")))
    cfg.attributes["database_url"] = url
    return cfg


def _head_and_previous() -> tuple[str, str]:
    """Revisão atual e a anterior a ela, lidas das migrações (não fixadas no teste)."""
    script = ScriptDirectory(str(resource_path("migrations")))
    head = script.get_current_head()
    assert head is not None
    previous = script.get_revision(head).down_revision
    assert isinstance(previous, str)
    return head, previous


def _client(db_file: Path) -> TestClient:
    security = build_security_settings(8000)
    app = create_app(
        security,
        engine=create_engine(f"sqlite+aiosqlite:///{db_file.as_posix()}"),
        kek_provider=StaticKekProvider(KEK),
        run_worker=False,
    )
    client = TestClient(app, base_url=LOCAL_BASE_URL)
    client.cookies.set("ac_token", security.token)
    return client


def test_reinstall_over_kept_data_migrates_and_opens_with_onboarding_done(
    tmp_path: Path,
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    db = data / "autochannel.db"
    url = f"sqlite+aiosqlite:///{db.as_posix()}"
    head, previous = _head_and_previous()
    upgrade_to_head(url)
    with _client(db) as client:
        project = client.post("/api/v1/projects", json={"name": "Canal de teste"})
        credential = client.post(
            "/api/v1/credentials",
            json={"provider": "gemini", "kind": "api_key", "label": "Gemini", "secret": "x"},
        )
        assert project.status_code == 201
        assert credential.status_code == 201

    # Simula a instalação anterior: esquema na revisão anterior, dados já gravados.
    command.downgrade(_alembic(url), previous)

    upgrade_to_head(url)  # o que o `serve` faz na subida (T02)

    with sqlite3.connect(db) as conn:
        version = conn.execute("select version_num from alembic_version").fetchone()[0]
        projects = conn.execute("select count(*) from projects").fetchone()[0]
        credentials = conn.execute("select count(*) from credentials").fetchone()[0]
    assert version == head
    assert projects == 1
    assert credentials == 1

    with _client(db) as client:
        onboarding = client.get("/api/v1/system/onboarding").json()
    assert onboarding["has_gemini_key"] is True
    assert onboarding["project_count"] == 1
    assert onboarding["completed"] is True

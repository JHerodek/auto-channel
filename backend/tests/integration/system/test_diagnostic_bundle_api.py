"""Geração do pacote pela API (F2-T12, passo 2): destino fixo em Exportações, sem segredos."""

import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import get_settings, installation_paths
from autochannel.db.engine import create_engine
from autochannel.db.migrate import upgrade_to_head
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL


def test_bundle_endpoint_writes_to_exports_without_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = tmp_path / "data"
    data.mkdir()
    db = data / "autochannel.db"
    upgrade_to_head(f"sqlite+aiosqlite:///{db.as_posix()}")
    (data / "kek.bin").write_bytes(b"KEK-SECRETA")
    monkeypatch.setenv("AUTOCHANNEL_DATA_DIR", str(data))
    get_settings.cache_clear()
    security = build_security_settings(8000)
    app = create_app(
        security,
        engine=create_engine(f"sqlite+aiosqlite:///{db.as_posix()}"),
        kek_provider=StaticKekProvider(b"K" * 32),
        run_worker=False,
    )
    with TestClient(app, base_url=LOCAL_BASE_URL) as client:
        client.cookies.set("ac_token", security.token)
        response = client.post("/api/v1/system/diagnostic-bundle")

    assert response.status_code == 201
    name = response.json()["name"]
    get_settings.cache_clear()
    exports = installation_paths(data).exports
    zip_path = exports / name
    assert zip_path.is_file()
    with zipfile.ZipFile(zip_path) as zf:
        names = zf.namelist()
        everything = b"".join(zf.read(n) for n in names)
    assert "autochannel.db" not in names
    assert b"KEK-SECRETA" not in everything

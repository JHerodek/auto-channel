"""API de vozes Piper (F2-T15, passo 4)."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from tests.conftest import LOCAL_BASE_URL

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.api.v1 import voices
from autochannel.config import get_settings
from autochannel.db.engine import create_engine
from autochannel.db.migrate import upgrade_to_head
from autochannel.providers.tts.piper_catalog import PiperVoice
from autochannel.secrets.kek import StaticKekProvider

VOICE = PiperVoice(
    id="pt_BR-teste-medium",
    language="pt-BR",
    model_url="https://huggingface.co/rhasspy/piper-voices/resolve/main/x.onnx",
    config_url="https://huggingface.co/rhasspy/piper-voices/resolve/main/x.onnx.json",
    sha256_model="a" * 64,
    sha256_config="b" * 64,
    size_mb=1,
    license_name="CC0",
    license_url="https://example.test/licenca",
    commercial_use_ok=True,
)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    data = tmp_path / "data"
    data.mkdir()
    db = data / "autochannel.db"
    upgrade_to_head(f"sqlite+aiosqlite:///{db.as_posix()}")
    monkeypatch.setenv("AUTOCHANNEL_DATA_DIR", str(data))
    # A pasta de vozes fica ao lado do banco de `DATABASE_URL` (no CI, a variável vem do ambiente).
    monkeypatch.setenv("DATABASE_URL", f"sqlite+aiosqlite:///{db.as_posix()}")
    get_settings.cache_clear()
    security = build_security_settings(8000)
    app = create_app(
        security,
        engine=create_engine(f"sqlite+aiosqlite:///{db.as_posix()}"),
        kek_provider=StaticKekProvider(b"V" * 32),
        run_worker=False,
    )
    test_client = TestClient(app, base_url=LOCAL_BASE_URL)
    test_client.cookies.set("ac_token", security.token)
    yield test_client
    get_settings.cache_clear()


def test_catalog_lists_only_validated_voices(client: TestClient) -> None:
    assert client.get("/api/v1/voices/catalog").json() == {"items": []}


def test_install_without_license_acceptance_is_refused(client: TestClient) -> None:
    response = client.post(
        "/api/v1/voices/pt_BR-teste-medium/actions/install",
        json={"accepted_license": False},
    )

    assert response.status_code == 422


def test_install_of_unvalidated_voice_is_not_found(client: TestClient) -> None:
    response = client.post(
        "/api/v1/voices/pt_BR-faber-medium/actions/install",
        json={"accepted_license": True},
    )

    assert response.status_code == 404


def test_accepted_install_enqueues_download_and_audits_license(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(voices, "load_catalog", lambda: [VOICE])

    response = client.post(
        f"/api/v1/voices/{VOICE.id}/actions/install", json={"accepted_license": True}
    )

    assert response.status_code == 202
    db = tmp_path / "data" / "autochannel.db"
    with sqlite3.connect(db) as conn:
        job = conn.execute("select type, status from jobs where type = 'voice.download'").fetchone()
        audit = conn.execute(
            "select action from audit_logs where action = 'voice.license_accepted'"
        ).fetchone()
    assert job == ("voice.download", "queued")
    assert audit == ("voice.license_accepted",)


def test_remove_deletes_only_the_voice_files(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(voices, "load_catalog", lambda: [VOICE])
    folder = tmp_path / "data" / "voices"
    folder.mkdir()
    (folder / f"{VOICE.id}.onnx").write_bytes(b"m")
    (folder / f"{VOICE.id}.onnx.json").write_bytes(b"c")
    (folder / "outra.onnx").write_bytes(b"x")

    response = client.delete(f"/api/v1/voices/{VOICE.id}")

    assert response.status_code == 204
    assert sorted(p.name for p in folder.iterdir()) == ["outra.onnx"]


def test_license_acceptance_must_be_a_real_boolean(client: TestClient) -> None:
    response = client.post(
        "/api/v1/voices/pt_BR-teste-medium/actions/install",
        json={"accepted_license": "true"},
    )

    assert response.status_code == 422

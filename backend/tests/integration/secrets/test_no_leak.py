import logging
import sqlite3
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine

from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.db.base import Base
from autochannel.db.engine import create_engine
from autochannel.secrets.errors import SecretsError
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL

CANARY = "SECRET-CANARY-123456"
FORBIDDEN_OUTPUT_FIELDS = {"secret", "encrypted_payload", "encrypted_dek"}


@pytest.fixture
def client(tmp_path: Path, local_security: SecuritySettings) -> TestClient:
    db_file = tmp_path / "leak.db"
    sync_engine = create_sync_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    app = create_app(
        local_security,
        engine=create_engine(f"sqlite+aiosqlite:///{db_file}"),
        kek_provider=StaticKekProvider(b"k" * 32),
    )
    test_client = TestClient(app, base_url=LOCAL_BASE_URL)
    test_client.cookies.set("ac_token", local_security.token)
    return test_client


def test_no_response_contains_the_secret(client: TestClient) -> None:
    created = client.post(
        "/api/v1/credentials",
        json={"provider": "gemini", "kind": "api_key", "label": "Principal", "secret": CANARY},
    )
    listed = client.get("/api/v1/credentials")
    credential_id = created.json()["id"]
    replaced = client.put(f"/api/v1/credentials/{credential_id}", json={"secret": CANARY + "X"})
    invalid = client.post(
        "/api/v1/credentials",
        json={"provider": "gemini", "kind": "nope", "label": "x", "secret": CANARY},
    )

    assert created.status_code == 201
    assert created.json()["last4"] == "3456"
    for response in (created, listed, replaced, invalid):
        assert CANARY not in response.text
        assert CANARY not in str(response.headers)


def test_secret_is_not_logged(
    client: TestClient, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    with caplog.at_level(logging.DEBUG):
        client.post(
            "/api/v1/credentials",
            json={"provider": "gemini", "kind": "api_key", "label": "x", "secret": CANARY},
        )
        client.get("/api/v1/credentials")

    captured = capsys.readouterr()
    assert CANARY not in caplog.text
    assert CANARY not in captured.out
    assert CANARY not in captured.err


def test_output_schemas_have_no_secret_fields(local_security: SecuritySettings) -> None:
    schema = create_app(local_security).openapi()
    schemas = schema["components"]["schemas"]
    for name, definition in schemas.items():
        if name.endswith("Out") or name == "CredentialView":
            properties = set(definition.get("properties", {}))
            assert not (properties & FORBIDDEN_OUTPUT_FIELDS), name


def test_deleting_a_project_deletes_its_credentials(client: TestClient, tmp_path: Path) -> None:
    project = client.post("/api/v1/projects", json={"name": "Canal Chaves"}).json()
    client.post(
        f"/api/v1/projects/{project['id']}/credentials",
        json={
            "provider": "gemini",
            "kind": "api_key",
            "label": "P",
            "secret": "AIzaSy-test-key-abcdef-0000",
        },
    )

    response = client.delete(
        f"/api/v1/projects/{project['id']}", params={"confirm": project["slug"]}
    )

    assert response.status_code == 204
    with sqlite3.connect(tmp_path / "leak.db") as conn:
        remaining = conn.execute(
            "SELECT COUNT(*) FROM credentials WHERE scope_type = 'project' AND scope_id = ?",
            (uuid.UUID(project["id"]).hex,),
        ).fetchone()
    assert remaining == (0,)


def test_envelope_cannot_be_moved_between_rows(local_security: SecuritySettings) -> None:
    """AAD liga o envelope à linha: copiar o payload de outra credencial do mesmo escopo falha."""
    from autochannel.secrets.crypto import Envelope, decrypt, encrypt
    from autochannel.secrets.service import ScopeRef, _aad

    scope = ScopeRef("global", None)
    first = uuid.uuid4()
    second = uuid.uuid4()
    kek = b"k" * 32
    env = encrypt(b"segredo-1", kek, _aad(scope, "gemini", "api_key", first))
    moved = Envelope(env.encrypted_payload, env.encrypted_dek, env.key_version)

    with pytest.raises(SecretsError):
        decrypt(moved, kek, _aad(scope, "gemini", "api_key", second))

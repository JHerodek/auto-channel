"""Chave de assinatura do agente: mostrada uma vez, guardada só cifrada (F6-T01b, passo 2)."""

import base64
import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from autochannel.agent.auth import open_signing_key
from autochannel.api.main import create_app
from autochannel.config import Settings
from autochannel.db.engine import create_engine
from autochannel.db.models.render_agent import RenderAgent
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import (
    HYBRID_BASE_URL,
    HYBRID_SETUP_TOKEN,
    complete_hybrid_setup,
    hybrid_security,
    migrated_db_url,
)
from tests.integration.agent.support import app_state

TEST_KEK = StaticKekProvider(b"k" * 32)

SECURITY = hybrid_security()


@pytest.fixture
def client(tmp_path: Path) -> Any:
    url = migrated_db_url(tmp_path)
    settings = Settings(
        deploy_profile="hybrid",
        AUTOCHANNEL_SETUP_TOKEN=HYBRID_SETUP_TOKEN,  # type: ignore[call-arg]
        database_url=url,
        run_worker=False,
        s3_bucket="autochannel-test",
    )
    app = create_app(
        SECURITY,
        kek_provider=TEST_KEK,
        engine=create_engine(url),
        run_worker=False,
        settings=settings,
    )
    test_client = TestClient(app, base_url=HYBRID_BASE_URL)
    test_client.cookies.set("ac_token", SECURITY.token)
    complete_hybrid_setup(test_client)
    with test_client:
        yield test_client


def test_signing_key_is_returned_once_and_stored_sealed(client: TestClient) -> None:
    response = client.post(
        "/api/v1/agents", json={"name": "pc-da-sala", "capabilities": ["ffmpeg"]}
    )
    assert response.status_code == 201, response.text
    body = response.json()
    key = base64.b64decode(body["signing_key"])
    assert len(key) == 32

    listing = client.get("/api/v1/agents").text
    assert "signing_key" not in listing
    assert body["signing_key"] not in listing

    factory = app_state(client).session_factory
    kek = app_state(client).kek
    agent_id = uuid.UUID(body["id"])

    async def read_row() -> tuple[bytes, bytes]:
        async with factory() as session:
            row = (
                await session.execute(select(RenderAgent).where(RenderAgent.id == agent_id))
            ).scalar_one()
            assert row.signing_key_enc is not None
            assert row.signing_key_dek is not None
            return row.signing_key_enc, row.signing_key_dek

    enc, dek = client.portal.call(read_row)  # type: ignore[union-attr]
    assert key not in enc
    assert key not in dek
    assert body["signing_key"].encode() not in enc
    assert open_signing_key(enc, dek, agent_id, kek) == key

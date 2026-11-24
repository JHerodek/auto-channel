"""OAuth genérico do TikTok (F5-T03 passo 3), com o TikTok simulado por `MockTransport`.

Porta do `state` = porta do servidor; uso único; plataforma sem fluxo responde 409.
"""

import asyncio
import json
import uuid
from pathlib import Path
from typing import cast
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import sessionmaker

from autochannel.db.engine import create_engine
from autochannel.db.models.social_account import SocialAccount
from autochannel.secrets.kek import StaticKekProvider
from autochannel.secrets.service import CredentialService, ScopeRef
from tests.integration.api.test_compliance import _project

KEK = StaticKekProvider(b"k" * 32)
SERVER_BASE = "http://127.0.0.1:49213"  # porta do servidor usada nos testes
APP_KEY = "test-app-0000"
APP_SECRET = "test-secret-0000"  # noqa: S105 (valor de teste)
OPEN_ID = "open-1"


def _tiktok_token_endpoint(request: httpx.Request) -> httpx.Response:
    assert request.url.host == "open.tiktokapis.com", request.url
    form = dict(httpx.QueryParams(request.content.decode()))
    if form.get("grant_type") == "authorization_code" and form.get("code") == "bad":
        return httpx.Response(400, json={"error": "invalid_grant"})
    return httpx.Response(
        200,
        json={
            "access_token": "test-access-0000",
            "refresh_token": "test-refresh-0000",
            "open_id": OPEN_ID,
            "expires_in": 7200,
            "refresh_expires_in": 15552000,
            "scope": "video.publish",
        },
    )


def _store_client(tmp_path: Path, project_id: str) -> None:
    async def run() -> None:
        engine = create_engine(f"sqlite+aiosqlite:///{tmp_path / 'full.db'}")

        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            await CredentialService(session, KEK).store(
                ScopeRef("project", uuid.UUID(project_id)),
                "tiktok_app",
                "oauth_client",
                "App TikTok",
                json.dumps({"client_key": APP_KEY, "client_secret": APP_SECRET}),
            )
            await session.commit()
        await engine.dispose()

    asyncio.run(run())


def _setup(full_client: TestClient, tmp_path: Path) -> str:
    project_id = _project(full_client)
    _store_client(tmp_path, project_id)
    app = cast(FastAPI, full_client.app)
    app.state.oauth_base_url = SERVER_BASE
    app.state.oauth_transport = httpx.MockTransport(_tiktok_token_endpoint)
    return project_id


def _accounts(tmp_path: Path) -> list[SocialAccount]:
    engine = create_sync_engine(f"sqlite:///{tmp_path / 'full.db'}")
    with sessionmaker(engine)() as session:
        rows = list(session.scalars(select(SocialAccount)))
    engine.dispose()
    return rows


def test_start_without_the_app_credentials_is_409(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    response = full_client.post(f"/api/v1/projects/{project_id}/oauth/tiktok/start")

    assert response.status_code == 409
    assert response.json()["code"] == "tiktok.client_not_configured"


def test_start_puts_the_server_port_in_the_state(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _setup(full_client, tmp_path)

    response = full_client.post(f"/api/v1/projects/{project_id}/oauth/tiktok/start")

    assert response.status_code == 200, response.text
    url = response.json()["authorize_url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    assert state.startswith("49213.")
    assert parse_qs(urlparse(url).query)["client_key"] == [APP_KEY]


def test_full_flow_connects_the_account_and_refuses_reuse(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _setup(full_client, tmp_path)
    started = full_client.post(f"/api/v1/projects/{project_id}/oauth/tiktok/start").json()
    state = parse_qs(urlparse(started["authorize_url"]).query)["state"][0]

    first = full_client.get("/api/v1/oauth/tiktok/callback", params={"code": "c", "state": state})
    second = full_client.get("/api/v1/oauth/tiktok/callback", params={"code": "c", "state": state})

    assert first.status_code == 200
    assert "conectada" in first.text
    assert second.status_code == 400
    accounts = _accounts(tmp_path)
    assert len(accounts) == 1
    assert accounts[0].platform == "tiktok"
    assert accounts[0].external_account_id == OPEN_ID
    assert accounts[0].capabilities == {"native_schedule": False, "public_post": False}


def test_a_state_with_another_port_is_refused(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _setup(full_client, tmp_path)
    started = full_client.post(f"/api/v1/projects/{project_id}/oauth/tiktok/start").json()
    state = parse_qs(urlparse(started["authorize_url"]).query)["state"][0]
    other_port_state = "50000." + state.split(".", 1)[1]

    response = full_client.get(
        "/api/v1/oauth/tiktok/callback", params={"code": "c", "state": other_port_state}
    )

    assert response.status_code == 400
    assert _accounts(tmp_path) == []


def test_a_refused_code_stores_nothing(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _setup(full_client, tmp_path)
    started = full_client.post(f"/api/v1/projects/{project_id}/oauth/tiktok/start").json()
    state = parse_qs(urlparse(started["authorize_url"]).query)["state"][0]

    response = full_client.get(
        "/api/v1/oauth/tiktok/callback", params={"code": "bad", "state": state}
    )

    assert response.status_code == 502
    assert _accounts(tmp_path) == []


def test_platforms_without_a_flow_are_409(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _setup(full_client, tmp_path)

    response = full_client.post(f"/api/v1/projects/{project_id}/oauth/instagram/start")

    assert response.status_code == 409
    assert response.json()["code"] == "oauth.platform_unavailable"

"""Callback genérico do OAuth (ADR-013, F5-T03 passo 3): `state` com porta, uso único e isenção.

Sem rede: o fluxo da rede é um fake registrado em `app.state.oauth_flows`.
"""

import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy.orm import Session

from autochannel.db.base import utcnow
from autochannel.db.models.oauth_state import OAuthState
from autochannel.domain.errors import DomainError

PORT = 49213
STATE_NONCE = "k3Jx0000"  # valor inventado


class FakeFlow:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls: list[dict[str, Any]] = []

    async def complete(
        self, session: Any, *, project_id: Any, code: str, code_verifier: str
    ) -> str:
        self.calls.append({"project_id": project_id, "code": code, "code_verifier": code_verifier})
        if self.fail:
            raise DomainError(code="oauth.rejected", title="Rede recusou", status=400)
        return "Conta conectada."


def _project(client: TestClient) -> uuid.UUID:
    response = client.post("/api/v1/projects", json={"name": "Canal Sono", "slug": "canal-sono"})
    assert response.status_code == 201, response.text
    return uuid.UUID(response.json()["id"])


def _sync_url(tmp_path: Path) -> str:
    # O arquivo já foi criado pelo fixture `full_client`; não migrar de novo (conflita o `users`).
    return f"sqlite:///{tmp_path / 'full.db'}"


def _add_state(
    tmp_path: Path,
    project_id: uuid.UUID,
    *,
    state: str,
    platform: str = "tiktok",
    expired: bool = False,
    used: bool = False,
) -> None:
    now = utcnow()
    engine = create_sync_engine(_sync_url(tmp_path))
    with Session(engine) as session:
        session.add(
            OAuthState(
                state=state,
                project_id=project_id,
                platform=platform,
                code_verifier="verifier-0000",
                created_at=now,
                expires_at=now - timedelta(minutes=1) if expired else now + timedelta(minutes=10),
                used_at=now if used else None,
            )
        )
        session.commit()
    engine.dispose()


def _used_at(tmp_path: Path, state: str) -> object:
    engine = create_sync_engine(_sync_url(tmp_path))
    with Session(engine) as session:
        row = session.get(OAuthState, state)
        value = row.used_at if row is not None else "ausente"
    engine.dispose()
    return value


def _setup(client: TestClient, flow: FakeFlow | None, platform: str = "tiktok") -> None:
    app: Any = client.app
    app.state.oauth_port = PORT
    app.state.oauth_flows = {platform: flow} if flow is not None else {}


def _call(client: TestClient, platform: str, state: str, code: str = "code-0000") -> Any:
    return client.get(f"/api/v1/oauth/{platform}/callback", params={"code": code, "state": state})


def test_happy_path_completes_and_consumes_the_state(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state)
    flow = FakeFlow()
    _setup(full_client, flow)

    response = _call(full_client, "tiktok", state)

    assert response.status_code == 200
    assert "Conta conectada." in response.text
    assert flow.calls == [
        {"project_id": project_id, "code": "code-0000", "code_verifier": "verifier-0000"}
    ]
    assert _used_at(tmp_path, state) is not None


def test_state_from_another_instance_port_is_refused(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(full_client)
    state = f"50000.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state)
    flow = FakeFlow()
    _setup(full_client, flow)

    response = _call(full_client, "tiktok", state)

    assert response.status_code == 400
    assert flow.calls == []
    assert _used_at(tmp_path, state) is None  # não foi gasto


def test_reused_state_is_refused(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state, used=True)
    flow = FakeFlow()
    _setup(full_client, flow)

    response = _call(full_client, "tiktok", state)

    assert response.status_code == 400
    assert "já foi concluído" in response.text
    assert flow.calls == []


def test_state_from_another_platform_is_refused(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state, platform="tiktok")
    flow = FakeFlow()
    app: Any = full_client.app
    app.state.oauth_port = PORT
    app.state.oauth_flows = {"x": flow}

    response = _call(full_client, "x", state)

    assert response.status_code == 400
    assert flow.calls == []


def test_expired_state_is_refused(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state, expired=True)
    _setup(full_client, FakeFlow())

    response = _call(full_client, "tiktok", state)

    assert response.status_code == 400
    assert "expirada" in response.text


def test_platform_without_flow_is_409_and_keeps_the_state(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state)
    _setup(full_client, None)

    response = _call(full_client, "tiktok", state)

    assert response.status_code == 409
    assert _used_at(tmp_path, state) is None  # o pedido segue válido até a rede ficar ativa


def test_rejected_exchange_keeps_the_state_spent(full_client: TestClient, tmp_path: Path) -> None:
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state)
    _setup(full_client, FakeFlow(fail=True))

    response = _call(full_client, "tiktok", state)

    assert response.status_code == 400
    assert "Rede recusou" in response.text
    assert _used_at(tmp_path, state) is not None  # não dá para tentar o mesmo código de novo


def test_unknown_platform_is_404(full_client: TestClient) -> None:
    _setup(full_client, FakeFlow(), platform="tiktok")
    response = _call(full_client, "evil", f"{PORT}.{STATE_NONCE}")
    assert response.status_code == 404


def test_malformed_state_is_refused(full_client: TestClient) -> None:
    _setup(full_client, FakeFlow())
    for bad in ["semponto", f"{PORT}.", f".{STATE_NONCE}", f"{PORT}x.{STATE_NONCE}"]:
        assert _call(full_client, "tiktok", bad).status_code == 400


def test_relay_callback_is_exempt_from_the_instance_token(
    full_client: TestClient, tmp_path: Path
) -> None:
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state)
    _setup(full_client, FakeFlow())
    full_client.cookies.clear()  # o navegador do sistema não tem o token da instância

    response = _call(full_client, "tiktok", state)

    assert response.status_code == 200  # a rota responde; o `state` é a segurança


def test_youtube_callback_refuses_a_state_from_another_platform(
    full_client: TestClient, tmp_path: Path
) -> None:
    # Um `state` de TikTok não pode ser gasto pelo callback do YouTube (revisão de segurança).
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state, platform="tiktok")
    full_client.app.state.oauth_port = PORT  # type: ignore[attr-defined]

    response = full_client.get(
        "/api/v1/oauth/youtube/callback", params={"code": "c-0000", "state": state}
    )

    assert response.status_code == 400
    assert _used_at(tmp_path, state) is None  # o pedido do TikTok segue válido


@pytest.mark.parametrize("platform", ["x"])
def test_networks_without_a_connection_flow_answer_a_clear_409(
    full_client: TestClient, tmp_path: Path, platform: str
) -> None:
    """O X segue sem fluxo (spike F5-T08): o relay responde 409 claro e não gasta o `state`."""
    project_id = _project(full_client)
    state = f"{PORT}.{STATE_NONCE}"
    _add_state(tmp_path, project_id, state=state, platform=platform)
    app: Any = full_client.app
    app.state.oauth_port = PORT  # `oauth_flows` fica como o app o cria
    assert platform not in app.state.oauth_flows
    assert set(app.state.oauth_flows) == {"tiktok", "instagram", "facebook"}

    response = _call(full_client, platform, state)

    assert response.status_code == 409
    assert "ainda não está ativa" in response.text
    assert response.headers["cache-control"] == "no-store"
    assert _used_at(tmp_path, state) is None

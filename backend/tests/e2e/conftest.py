"""Harness do E2E (F1-T29): app real com worker ligado, perfil dev e provedores fake.

Nada aqui fala com rede: o LLM é um fake programado por schema (`ScriptedLLM`), e a voz, o
alinhamento e o stock usam os fakes do próprio app. O worker roda dentro do lifespan do app.
"""

import socket
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from autochannel.api.main import create_app
from autochannel.api.security import build_security_settings
from autochannel.config import get_settings
from autochannel.db.engine import create_engine
from autochannel.secrets.kek import StaticKekProvider
from tests.conftest import LOCAL_BASE_URL, migrated_db_url
from tests.e2e.fakes import ScriptedLLM


def wait_for[T](
    condition: Callable[[], T | None], timeout: float = 90.0, first_delay: float = 0.05
) -> T:
    """Consulta `condition` com espera crescente até devolver algo que não seja None."""
    deadline = time.monotonic() + timeout
    delay = first_delay
    while True:
        value = condition()
        if value is not None:
            return value
        if time.monotonic() >= deadline:
            raise AssertionError(f"condição não satisfeita em {timeout:.0f} s")
        time.sleep(delay)
        delay = min(delay * 1.6, 1.0)


@pytest.fixture
def e2e_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setenv("DEPLOY_PROFILE", "dev")
    monkeypatch.setenv("STORAGE_ROOT", str(tmp_path / "storage"))
    monkeypatch.setenv("AUTOCHANNEL_RUN_WORKER", "1")
    get_settings.cache_clear()
    security = build_security_settings(8000)
    app = create_app(
        security,
        engine=create_engine(migrated_db_url(tmp_path, "e2e.db")),
        kek_provider=StaticKekProvider(b"k" * 32),
        run_worker=True,
    )
    try:
        with TestClient(app, base_url=LOCAL_BASE_URL) as client:
            client.cookies.set("ac_token", security.token)
            yield client
    finally:
        get_settings.cache_clear()


@pytest.fixture
def fake_providers(monkeypatch: pytest.MonkeyPatch) -> ScriptedLLM:
    """LLM programado no lugar do fake do registro, e vídeo curto (24 s) para render rápido."""
    import autochannel.pipeline.script as script_module
    import autochannel.providers.registry as registry_module

    llm = ScriptedLLM()
    monkeypatch.setattr(registry_module, "FakeLLMProvider", lambda model: llm)
    monkeypatch.setattr(script_module, "DEFAULT_TARGET_S", 24.0)
    return llm


@pytest.fixture(autouse=True)
def no_external_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Socket guard (F1-T29): só loopback. Qualquer conexão externa falha o teste."""
    real_connect = socket.socket.connect

    def guarded(self: socket.socket, address: Any) -> None:
        host = address[0] if isinstance(address, tuple) else str(address)
        # AF_UNIX does not exist on Windows, so compare by name to keep mypy happy there.
        if self.family.name == "AF_UNIX" or host in {"127.0.0.1", "::1", "localhost"}:
            return real_connect(self, address)
        raise AssertionError(f"conexão externa bloqueada no E2E: {host}")

    monkeypatch.setattr(socket.socket, "connect", guarded)

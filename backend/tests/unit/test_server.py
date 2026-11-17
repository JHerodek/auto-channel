import os
from collections.abc import Callable

import pytest
import uvicorn

from autochannel import server


@pytest.fixture(autouse=True)
def migrate_calls(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Troca a migração real por um registro: os testes não tocam em banco nenhum."""
    calls: list[str] = []
    monkeypatch.setattr(server, "upgrade_to_head", lambda: calls.append("migrate"))
    return calls


def test_serve_applies_migrations_before_starting_the_server(
    monkeypatch: pytest.MonkeyPatch, migrate_calls: list[str]
) -> None:
    monkeypatch.delenv("AUTOCHANNEL_IN_CONTAINER", raising=False)
    order: list[str] = []
    monkeypatch.setattr(server, "upgrade_to_head", lambda: order.append("migrate"))
    monkeypatch.setattr(uvicorn.Server, "run", lambda self: order.append("serve"))

    server.serve(host="127.0.0.1", port=8000)

    assert order == ["migrate", "serve"]
    assert migrate_calls == []


def test_serve_refuses_public_bind_outside_container(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("AUTOCHANNEL_IN_CONTAINER", raising=False)
    calls: list[object] = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: calls.append((a, k)))

    with pytest.raises(SystemExit):
        server.serve(host="0.0.0.0")  # noqa: S104

    assert calls == []


def _capture(calls: list[dict[str, object]]) -> Callable[[uvicorn.Server], None]:
    """Substitui `Server.run` (que bloquearia) e registra o host/porta efetivos."""

    def run(self: uvicorn.Server) -> None:
        calls.append({"host": self.config.host, "port": self.config.port})

    return run


def test_serve_allows_any_bind_inside_container(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTOCHANNEL_IN_CONTAINER", "1")
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(uvicorn.Server, "run", _capture(calls))

    server.serve(host="0.0.0.0", port=8000)  # noqa: S104

    assert calls == [{"host": "0.0.0.0", "port": 8000}]  # noqa: S104


def test_serve_binds_localhost_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTOCHANNEL_IN_CONTAINER", raising=False)
    calls: list[dict[str, object]] = []
    monkeypatch.setattr(uvicorn.Server, "run", _capture(calls))

    server.serve(port=8123)

    assert calls == [{"host": "127.0.0.1", "port": 8123}]


def test_serve_reload_uses_import_string_and_port_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTOCHANNEL_IN_CONTAINER", raising=False)
    monkeypatch.delenv("AUTOCHANNEL_PORT", raising=False)
    calls: list[tuple[tuple[object, ...], dict[str, object]]] = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **k: calls.append((a, k)))

    server.serve(port=8123, reload=True)

    assert calls == [
        (
            ("autochannel.api.main:app",),
            {"host": "127.0.0.1", "port": 8123, "reload": True},
        )
    ]
    assert os.environ["AUTOCHANNEL_PORT"] == "8123"
    monkeypatch.delenv("AUTOCHANNEL_PORT", raising=False)

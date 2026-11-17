import asyncio
from collections.abc import AsyncGenerator, MutableMapping
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from autochannel.api.events import EventBus
from autochannel.api.main import create_app
from autochannel.api.security import SecuritySettings
from autochannel.api.v1.events import stream_events
from autochannel.db.engine import create_engine
from tests.conftest import LOCAL_BASE_URL, migrated_db_url


class _FakeRequest:
    async def is_disconnected(self) -> bool:
        return False


async def _raw_sse(
    app: FastAPI,
    token: str,
    bus: EventBus,
    *,
    until_text: str,
    publish: bool,
) -> tuple[int, str, str]:
    """Chama o ASGI direto: lê o SSE até `until_text` e desconecta (TestClient bufferizaria)."""
    disconnect = asyncio.Event()
    status = 0
    content_type = ""
    body = ""
    headers = [
        (b"host", b"127.0.0.1:8000"),
        (b"cookie", f"ac_token={token}".encode()),
        (b"accept", b"text/event-stream"),
    ]
    scope: dict[str, Any] = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/api/v1/events",
        "raw_path": b"/api/v1/events",
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": ("127.0.0.1", 50000),
        "server": ("127.0.0.1", 8000),
    }

    async def receive() -> MutableMapping[str, Any]:
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message: MutableMapping[str, Any]) -> None:
        nonlocal status, content_type, body
        if message["type"] == "http.response.start":
            status = message["status"]
            for name, value in message.get("headers", []):
                if name == b"content-type":
                    content_type = value.decode()
        elif message["type"] == "http.response.body":
            body += message.get("body", b"").decode()
            if until_text in body:
                disconnect.set()

    task = asyncio.create_task(app(scope, receive, send))
    if publish:
        for _ in range(200):
            if bus.subscriber_count == 1:
                break
            await asyncio.sleep(0.01)
        bus.publish("job.updated", {"job_id": "abc", "status": "leased"})
    await asyncio.wait_for(task, timeout=5)
    return status, content_type, body


async def test_sse_streams_a_published_event(
    local_security: SecuritySettings, tmp_path: Path
) -> None:
    app = create_app(
        local_security,
        engine=create_engine(migrated_db_url(tmp_path)),
        run_worker=False,
    )
    bus: EventBus = app.state.event_bus

    status, content_type, body = await _raw_sse(
        app,
        local_security.token,
        bus,
        until_text="event: job.updated",
        publish=True,
    )

    assert status == 200
    assert content_type.startswith("text/event-stream")
    assert "event: job.updated" in body
    assert '"status": "leased"' in body


async def test_disconnect_leaves_no_subscriber_behind(local_security: SecuritySettings) -> None:
    bus = EventBus()
    consumer: AsyncGenerator[str, None] = stream_events(_FakeRequest(), bus, None, 0)  # type: ignore[arg-type]
    task = asyncio.create_task(anext(consumer))
    for _ in range(200):
        if bus.subscriber_count == 1:
            break
        await asyncio.sleep(0.01)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    await consumer.aclose()
    await asyncio.sleep(0.1)

    assert bus.subscriber_count == 0


def test_sse_requires_token_and_local_origin(local_security: SecuritySettings) -> None:
    app = create_app(local_security, run_worker=False)
    client = TestClient(app, base_url=LOCAL_BASE_URL)

    no_token = client.get("/api/v1/events")
    client.cookies.set("ac_token", local_security.token)
    hostile = client.get("/api/v1/events", headers={"Origin": "https://evil.example"})

    assert no_token.status_code == 401
    assert hostile.status_code == 403
    assert hostile.json()["code"] == "security.invalid_origin"

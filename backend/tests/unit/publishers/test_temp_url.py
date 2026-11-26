"""URL pública temporária (F5-T06): um arquivo, token, Range, expiração e salvaguardas."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from autochannel.domain.errors import DomainError
from autochannel.jobs.errors import RetryableError
from autochannel.publishers.temp_url import (
    FakeTunnelProvider,
    OneFileServer,
    open_public_url,
    safe_download_name,
)

START = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
PAYLOAD = bytes(range(256)) * 40  # 10 240 bytes


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def storage(tmp_path: Path) -> Path:
    (tmp_path / "renders").mkdir()
    (tmp_path / "renders" / "short.mp4").write_bytes(PAYLOAD)
    return tmp_path


def _client(server: OneFileServer) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=server), base_url="http://test")


async def test_the_right_url_serves_the_bytes_and_then_the_token_is_spent(storage: Path) -> None:
    clock = Clock()
    server = OneFileServer(storage / "renders" / "short.mp4", clock=clock)
    async with _client(server) as client:
        first = await client.get(server.path)
        second = await client.get(server.path)

    assert first.status_code == 200
    assert first.content == PAYLOAD
    assert second.status_code == 404  # download completo: o token não vale mais


async def test_a_wrong_token_is_404(storage: Path) -> None:
    server = OneFileServer(storage / "renders" / "short.mp4", clock=Clock())
    async with _client(server) as client:
        response = await client.get("/wrong-token/short.mp4")

    assert response.status_code == 404


async def test_other_methods_are_405(storage: Path) -> None:
    server = OneFileServer(storage / "renders" / "short.mp4", clock=Clock())
    async with _client(server) as client:
        response = await client.post(server.path)

    assert response.status_code == 405


async def test_range_returns_the_requested_slice(storage: Path) -> None:
    server = OneFileServer(storage / "renders" / "short.mp4", clock=Clock())
    async with _client(server) as client:
        response = await client.get(server.path, headers={"Range": "bytes=0-99"})

    assert response.status_code == 206
    assert response.content == PAYLOAD[:100]
    assert response.headers["content-range"] == f"bytes 0-99/{len(PAYLOAD)}"


async def test_the_link_expires_after_fifteen_minutes(storage: Path) -> None:
    clock = Clock()
    server = OneFileServer(
        storage / "renders" / "short.mp4", clock=clock, ttl=timedelta(minutes=15)
    )
    clock.now = START + timedelta(minutes=16)
    async with _client(server) as client:
        response = await client.get(server.path)

    assert response.status_code == 404


async def test_head_returns_headers_without_body(storage: Path) -> None:
    server = OneFileServer(storage / "renders" / "short.mp4", clock=Clock())
    async with _client(server) as client:
        response = await client.head(server.path)

    assert response.status_code == 200
    assert response.headers["content-length"] == str(len(PAYLOAD))
    assert response.content == b""


def test_download_names_are_sanitized() -> None:
    assert safe_download_name("../../etc/pass wd.mp4") == "etc_pass_wd.mp4"
    assert safe_download_name("...") == "video.mp4"
    assert len(safe_download_name("a" * 300)) <= 80


async def test_only_files_inside_the_storage_are_offered(storage: Path) -> None:
    tunnel = FakeTunnelProvider()
    with pytest.raises(DomainError):
        open_public_url(storage, "../secret.mp4", tunnel)
    with pytest.raises(DomainError):
        open_public_url(storage, "renders/missing.mp4", tunnel)


async def test_one_active_file_at_a_time_and_the_tunnel_is_closed(storage: Path) -> None:
    tunnel = FakeTunnelProvider()
    session = open_public_url(storage, "renders/short.mp4", tunnel, clock=Clock())
    async with session as url:
        assert url.startswith("https://example.invalid/")
        other = open_public_url(storage, "renders/short.mp4", FakeTunnelProvider(), clock=Clock())
        with pytest.raises(RetryableError) as info:
            async with other:
                pass
        assert info.value.code == "temp_url.busy"
    assert tunnel.closed == 1


async def test_a_suffix_range_does_not_spend_the_token(storage: Path) -> None:
    server = OneFileServer(storage / "renders" / "short.mp4", clock=Clock())
    async with _client(server) as client:
        tail = await client.get(server.path, headers={"Range": "bytes=-1"})
        again = await client.get(server.path)

    assert tail.status_code == 206
    assert tail.content == PAYLOAD[-1:]
    assert again.status_code == 200  # a entrega parcial não encerrou o link


async def test_the_file_is_served_on_a_loopback_port_that_closes_after_use(storage: Path) -> None:
    # O arquivo sobe num listener próprio em 127.0.0.1 (nunca na API), sem log de acesso,
    # e a porta fecha quando a sessão termina.
    tunnel = FakeTunnelProvider()
    session = open_public_url(storage, "renders/short.mp4", tunnel, clock=Clock())
    async with session as url:
        port = tunnel.opened[0]
        assert port > 0
        path = url.removeprefix("https://example.invalid")
        async with httpx.AsyncClient() as client:
            response = await client.get(f"http://127.0.0.1:{port}{path}")
        assert response.status_code == 200
        assert response.content == PAYLOAD
        assert response.headers["cache-control"] == "no-store, private"
    async with httpx.AsyncClient() as client:
        with pytest.raises(httpx.ConnectError):
            await client.get(f"http://127.0.0.1:{port}{path}")


async def test_a_giant_range_number_is_416_not_a_crash(storage: Path) -> None:
    server = OneFileServer(storage / "renders" / "short.mp4", clock=Clock())
    async with _client(server) as client:
        huge = await client.get(server.path, headers={"Range": f"bytes={'9' * 5000}-"})
        huge_suffix = await client.get(server.path, headers={"Range": f"bytes=-{'9' * 5000}"})
        ok = await client.get(server.path)

    assert huge.status_code == 416
    assert huge_suffix.status_code == 416
    assert ok.status_code == 200  # o servidor segue de pé


async def test_token_is_spent_by_the_sum_of_delivered_bytes_not_one_get(storage: Path) -> None:
    server = OneFileServer(storage / "renders" / "short.mp4", clock=Clock())
    half = len(PAYLOAD) // 2
    async with _client(server) as client:
        first = await client.get(server.path, headers={"Range": f"bytes=0-{half - 1}"})
        assert not server.completed  # só metade entregue
        second = await client.get(server.path, headers={"Range": f"bytes={half}-"})
        third = await client.get(server.path)

    assert first.content + second.content == PAYLOAD
    assert server.completed
    assert third.status_code == 404


async def test_repeating_the_same_range_does_not_complete_the_token(storage: Path) -> None:
    server = OneFileServer(storage / "renders" / "short.mp4", clock=Clock())
    async with _client(server) as client:
        for _ in range(3):
            await client.get(server.path, headers={"Range": "bytes=0-99"})
        again = await client.get(server.path, headers={"Range": "bytes=0-99"})

    assert not server.completed
    assert again.status_code == 206


async def test_full_get_cut_short_does_not_complete(storage: Path) -> None:
    """Entrega interrompida (expirou no meio) não pode marcar `completed`."""
    clock = Clock()
    big = storage / "renders" / "big.mp4"
    big.write_bytes(b"x" * (200 * 1024))  # vários pedaços de 64 KiB
    server = OneFileServer(big, clock=clock)
    sent: list[dict[str, object]] = []

    async def send(message: dict[str, object]) -> None:
        sent.append(message)
        if message["type"] == "http.response.body":
            clock.now = START + timedelta(hours=1)  # expira após o primeiro pedaço

    async def receive() -> dict[str, object]:
        return {"type": "http.request"}

    scope = {"type": "http", "method": "GET", "path": server.path, "headers": []}
    await server(scope, receive, send)  # type: ignore[arg-type]
    assert not server.completed

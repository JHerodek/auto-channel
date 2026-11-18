"""Upload retomável do YouTube (F1-T24a) com um servidor simulado em `httpx.MockTransport`.

Nenhum teste fala com o Google: o transporte é um handler local.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import RetryableError
from autochannel.publishers.base import PublicationInput, UploadContext
from autochannel.publishers.errors import AuthRejectedError, QuotaExceededError
from autochannel.publishers.youtube.publisher import YouTubePublisher
from autochannel.publishers.youtube.upload import (
    UPLOAD_URL,
    metadata_body,
    parse_next_offset,
    plan_chunks,
)

MIB = 1024 * 1024
TOTAL = 20 * MIB
SESSION = "https://upload.example/session-1"
STUB_CREDENTIAL = "test-key-0000"  # valor inventado, só para os testes


def _video(tmp_path: Path, size: int = TOTAL) -> Path:
    path = tmp_path / "video.mp4"
    path.write_bytes(bytes(i % 251 for i in range(size)))
    return path


def _pub(video: Path, thumb: Path | None = None) -> PublicationInput:
    return PublicationInput(
        video_path=video,
        title="Sono: 3 hábitos",
        description="Descrição",
        tags=["sono"],
        thumbnail_path=thumb,
        publish_at=datetime(2026, 12, 1, 15, 0, tzinfo=UTC),
    )


class FakeServer:
    """Recebe o upload; `fail_put_at` faz a PUT de dados falhar uma vez (queda de rede)."""

    def __init__(
        self,
        *,
        total: int = TOTAL,
        fail_put_at: int | None = None,
        start_status: int = 200,
        start_body: dict[str, Any] | None = None,
    ) -> None:
        self.total = total
        self.received = 0
        self.fail_put_at = fail_put_at
        self.start_status = start_status
        self.start_body = start_body
        self.requests: list[httpx.Request] = []
        self.authorizations: list[str] = []
        self.thumbnail_status = 200
        self.thumbnail_network_error = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.authorizations.append(request.headers.get("Authorization", ""))
        if request.method == "POST" and str(request.url).startswith(UPLOAD_URL):
            if self.start_status != 200:
                return httpx.Response(self.start_status, json=self.start_body or {})
            return httpx.Response(200, headers={"Location": SESSION})
        if request.method == "POST" and "thumbnails/set" in str(request.url):
            if self.thumbnail_network_error:
                raise httpx.ConnectError("queda de rede")
            if self.thumbnail_status != 200:
                reason = "forbidden"
                return httpx.Response(
                    self.thumbnail_status,
                    json={"error": {"errors": [{"reason": reason}]}},
                )
            return httpx.Response(200, json={})
        if request.method == "PUT" and str(request.url) == SESSION:
            content_range = request.headers["Content-Range"]
            if content_range.startswith("bytes */"):
                if self.received == 0:
                    return httpx.Response(308)
                return httpx.Response(308, headers={"Range": f"bytes=0-{self.received - 1}"})
            span = content_range.removeprefix("bytes ").split("/")[0]
            start, end = (int(part) for part in span.split("-"))
            if self.fail_put_at == start:
                self.fail_put_at = None
                raise httpx.ConnectError("queda de rede")
            assert start == self.received, "o cliente pulou bytes"
            self.received = end + 1
            if self.received == self.total:
                return httpx.Response(200, json={"id": "vid123"})
            return httpx.Response(308, headers={"Range": f"bytes=0-{self.received - 1}"})
        raise AssertionError(f"requisição inesperada: {request.method} {request.url}")

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)


def _ctx(
    server: FakeServer,
    saved: list[dict[str, Any]],
    *,
    resume: dict[str, Any] | None = None,
    renew: Callable[[], Any] | None = None,
) -> UploadContext:
    async def save(state: dict[str, Any]) -> None:
        saved.append(dict(state))

    return UploadContext(
        access_token=STUB_CREDENTIAL,
        save_state=save,
        resume_state=resume,
        refresh_access_token=renew,
        transport=server.transport,
    )


def test_plan_chunks_matches_the_spec_example() -> None:
    assert plan_chunks(TOTAL) == [
        (0, 8 * MIB - 1),
        (8 * MIB, 16 * MIB - 1),
        (16 * MIB, 20 * MIB - 1),
    ]


def test_plan_chunks_rejects_empty_file_and_unaligned_chunks() -> None:
    with pytest.raises(ValueError, match="vazio"):
        plan_chunks(0)
    with pytest.raises(ValueError, match="256 KiB"):
        plan_chunks(TOTAL, chunk=1000)


def test_parse_next_offset_reads_the_range_header() -> None:
    assert parse_next_offset("bytes=0-99", 0) == 100
    assert parse_next_offset(None, 7) == 7


def test_metadata_sends_publish_at_in_utc_with_synthetic_media_flag(tmp_path: Path) -> None:
    body = metadata_body(_pub(_video(tmp_path, 1)))

    assert body["status"]["privacyStatus"] == "private"
    assert body["status"]["publishAt"] == "2026-12-01T15:00:00Z"
    assert body["status"]["containsSyntheticMedia"] is True
    assert body["snippet"]["defaultLanguage"] == "pt-BR"


async def test_three_parts_are_sent_in_order_and_return_the_video_id(tmp_path: Path) -> None:
    server = FakeServer()
    saved: list[dict[str, Any]] = []
    video = _video(tmp_path)

    result = await YouTubePublisher().upload(_pub(video), _ctx(server, saved))

    assert result.external_id == "vid123"
    puts = [r.headers["Content-Range"] for r in server.requests if r.method == "PUT"]
    assert puts == [
        f"bytes 0-{8 * MIB - 1}/{TOTAL}",
        f"bytes {8 * MIB}-{16 * MIB - 1}/{TOTAL}",
        f"bytes {16 * MIB}-{TOTAL - 1}/{TOTAL}",
    ]
    assert saved[0] == {"session_uri": SESSION, "bytes_sent": 0}
    assert saved[-1]["bytes_sent"] == 16 * MIB


async def test_a_dropped_part_resumes_from_what_the_server_has(tmp_path: Path) -> None:
    server = FakeServer(fail_put_at=8 * MIB)
    saved: list[dict[str, Any]] = []

    result = await YouTubePublisher().upload(_pub(_video(tmp_path)), _ctx(server, saved))

    assert result.external_id == "vid123"
    puts = [r.headers["Content-Range"] for r in server.requests if r.method == "PUT"]
    assert puts[1] == f"bytes {8 * MIB}-{16 * MIB - 1}/{TOTAL}"  # a parte que caiu
    assert puts[2] == f"bytes */{TOTAL}"  # consulta ao servidor
    assert puts[3] == f"bytes {8 * MIB}-{16 * MIB - 1}/{TOTAL}"  # retoma dali, sem pular


async def test_resuming_a_saved_session_asks_the_server_first(tmp_path: Path) -> None:
    server = FakeServer()
    server.received = 8 * MIB  # o servidor já tem a primeira parte
    saved: list[dict[str, Any]] = []
    resume = {"session_uri": SESSION, "bytes_sent": 0}

    result = await YouTubePublisher().upload(
        _pub(_video(tmp_path)), _ctx(server, saved, resume=resume)
    )

    assert result.external_id == "vid123"
    assert not any(r.method == "POST" for r in server.requests)  # não inicia outra sessão


async def test_quota_exhausted_on_start_is_a_quota_error(tmp_path: Path) -> None:
    server = FakeServer(
        start_status=403,
        start_body={"error": {"errors": [{"reason": "quotaExceeded"}]}},
    )

    with pytest.raises(QuotaExceededError):
        await YouTubePublisher().upload(_pub(_video(tmp_path)), _ctx(server, []))


async def test_unauthorized_without_renewal_fails_at_once(tmp_path: Path) -> None:
    server = FakeServer(start_status=401, start_body={})

    with pytest.raises(AuthRejectedError):
        await YouTubePublisher().upload(_pub(_video(tmp_path)), _ctx(server, []))


async def test_unauthorized_renews_the_token_once_and_retries(tmp_path: Path) -> None:
    server = FakeServer(start_status=401, start_body={})
    renewed: list[str] = []

    async def renew() -> str:
        renewed.append("new-token")
        server.start_status = 200  # o POST repetido passa
        return "new-token"

    result = await YouTubePublisher().upload(_pub(_video(tmp_path)), _ctx(server, [], renew=renew))

    assert result.external_id == "vid123"
    assert renewed == ["new-token"]
    assert server.authorizations[-1] == "Bearer new-token"


async def test_thumbnail_failure_keeps_the_video_and_records_the_error(tmp_path: Path) -> None:
    server = FakeServer()
    server.thumbnail_status = 403
    thumb = tmp_path / "thumb.jpg"
    thumb.write_bytes(b"\xff\xd8fake-jpeg")

    result = await YouTubePublisher().upload(_pub(_video(tmp_path), thumb), _ctx(server, []))

    assert result.external_id == "vid123"
    assert result.thumbnail_error is not None
    assert result.quota_units_used == 1600  # só o videos.insert contou


async def test_thumbnail_network_failure_keeps_the_video_id(tmp_path: Path) -> None:
    server = FakeServer()
    server.thumbnail_network_error = True
    thumb = tmp_path / "thumb.jpg"
    thumb.write_bytes(b"\xff\xd8fake-jpeg")

    result = await YouTubePublisher().upload(_pub(_video(tmp_path), thumb), _ctx(server, []))

    assert result.external_id == "vid123"  # o id não pode se perder: senão o vídeo duplicaria
    assert result.thumbnail_error is not None


async def test_thumbnail_success_counts_its_quota_units(tmp_path: Path) -> None:
    server = FakeServer()
    thumb = tmp_path / "thumb.jpg"
    thumb.write_bytes(b"\xff\xd8ok")

    result = await YouTubePublisher().upload(_pub(_video(tmp_path), thumb), _ctx(server, []))

    assert result.thumbnail_error is None
    assert result.quota_units_used == 1650


async def test_server_error_is_retryable_not_permanent(tmp_path: Path) -> None:
    server = FakeServer(start_status=503, start_body={})

    with pytest.raises(RetryableError):
        await YouTubePublisher().upload(_pub(_video(tmp_path)), _ctx(server, []))

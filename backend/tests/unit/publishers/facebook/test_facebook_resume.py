"""Facebook (F5-T20): marcador de `finish`, retomada sem reenvio, respostas inesperadas e stream."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import PublicationInput, UploadContext, VideoInfo
from autochannel.publishers.facebook import publisher as fb_module
from autochannel.publishers.facebook.publisher import FacebookPublisher

STUB_TOKEN = "test-token-0000"  # noqa: S105 (valor inventado)
PAGE_ID = "123456"
VIDEO_ID = "987654"
UPLOAD = "rupload.facebook.com"
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)


class Meta:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.forms: list[dict[str, str]] = []
        self.finish_failures: list[int] = []
        self.upload_hits = 0
        self.video_status = "ready"
        self.start_body: dict[str, Any] = {
            "video_id": VIDEO_ID,
            "upload_url": f"https://{UPLOAD}/fb/{VIDEO_ID}",
        }

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(f"{request.method} {path}")
        if request.url.host == UPLOAD:
            self.upload_hits += 1
            return httpx.Response(200, json={"success": True})
        if request.method == "GET":
            return httpx.Response(200, json={"status": {"video_status": self.video_status}})
        if request.method == "POST" and path.endswith("/video_reels"):
            form = dict(httpx.QueryParams(request.content.decode()))
            self.forms.append(form)
            if form["upload_phase"] == "start":
                return httpx.Response(200, json=self.start_body)
            if self.finish_failures:
                return httpx.Response(self.finish_failures.pop(0))
            return httpx.Response(200, json={"success": True})
        raise AssertionError(f"chamada inesperada: {request.method} {request.url}")

    @property
    def uploads(self) -> int:
        return self.upload_hits

    def finishes(self) -> int:
        return sum(1 for form in self.forms if form["upload_phase"] == "finish")


def _ctx(
    transport: httpx.AsyncBaseTransport,
    saved: list[dict[str, Any]],
    resume: dict[str, Any] | None = None,
) -> UploadContext:
    async def save(state: dict[str, Any]) -> None:
        saved.append(dict(state))

    return UploadContext(
        access_token=STUB_TOKEN, save_state=save, resume_state=resume, transport=transport
    )


def _pub(path: Path, size: int = 1000) -> PublicationInput:
    path.write_bytes(b"\x01" * size)
    info = VideoInfo(size_bytes=size, duration_s=20.0, width=1080, height=1920)
    return PublicationInput(
        video_path=path,
        title="Sono",
        description="",
        tags=[],
        caption="Dormir",
        video_info=info,
        external_account_id=PAGE_ID,
    )


def _publisher() -> FacebookPublisher:
    return FacebookPublisher(poll_interval_s=0.0, clock=lambda: NOW)


async def test_finish_failure_saves_the_marker_and_the_retry_does_not_resend_the_bytes(
    tmp_path: Path,
) -> None:
    meta = Meta()
    saved: list[dict[str, Any]] = []
    meta.finish_failures = [503]
    pub = _pub(tmp_path / "a.mp4")

    with pytest.raises(RetryableError):
        await _publisher().upload(pub, _ctx(httpx.MockTransport(meta.handle), saved))
    assert saved[-1]["finishing"] is True
    assert saved[-1]["bytes_sent"] == 1000

    meta.video_status = "processing"  # o finish não chegou: o vídeo ainda não foi publicado
    result = await _publisher().upload(
        pub, _ctx(httpx.MockTransport(meta.handle), [], resume=saved[-1])
    )

    assert result.external_id == VIDEO_ID
    assert meta.uploads == 1  # os bytes foram uma vez só
    assert f"GET /v21.0/{VIDEO_ID}" in meta.calls  # consultou o estado antes de repetir


async def test_retry_after_a_finish_that_reached_meta_does_not_finish_twice(
    tmp_path: Path,
) -> None:
    meta = Meta()
    saved: list[dict[str, Any]] = []
    meta.finish_failures = [503]  # o finish chegou, mas a resposta se perdeu
    pub = _pub(tmp_path / "a.mp4")
    with pytest.raises(RetryableError):
        await _publisher().upload(pub, _ctx(httpx.MockTransport(meta.handle), saved))

    meta.video_status = "ready"
    result = await _publisher().upload(
        pub, _ctx(httpx.MockTransport(meta.handle), [], resume=saved[-1])
    )

    assert result.external_id == VIDEO_ID
    assert meta.finishes() == 1  # só o primeiro finish (o que falhou na resposta)
    assert meta.uploads == 1


async def test_a_network_failure_on_finish_is_retryable_and_resumes(tmp_path: Path) -> None:
    meta = Meta()
    saved: list[dict[str, Any]] = []
    pub = _pub(tmp_path / "a.mp4")
    fail = {"on": True}

    def handler(request: httpx.Request) -> httpx.Response:
        if fail["on"] and request.content and b"upload_phase=finish" in request.content:
            raise httpx.ConnectError("queda", request=request)
        return meta.handle(request)

    with pytest.raises(RetryableError):
        await _publisher().upload(pub, _ctx(httpx.MockTransport(handler), saved))
    fail["on"] = False
    meta.video_status = "processing"
    await _publisher().upload(pub, _ctx(httpx.MockTransport(handler), [], resume=saved[-1]))

    assert meta.uploads == 1


@pytest.mark.parametrize(
    "body",
    [{}, {"video_id": VIDEO_ID}, {"upload_url": f"https://{UPLOAD}/x"}, {"video_id": None}],
)
async def test_start_response_without_fields_is_a_permanent_response_error(
    tmp_path: Path, body: dict[str, Any]
) -> None:
    meta = Meta()
    meta.start_body = body
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(
            _pub(tmp_path / "a.mp4"), _ctx(httpx.MockTransport(meta.handle), [])
        )
    assert info.value.code == "facebook.response"


async def test_malformed_video_id_from_start_is_refused_before_the_bytes(tmp_path: Path) -> None:
    meta = Meta()
    meta.start_body = {"video_id": "1/../me", "upload_url": f"https://{UPLOAD}/x"}
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(
            _pub(tmp_path / "a.mp4"), _ctx(httpx.MockTransport(meta.handle), [])
        )
    assert info.value.code == "facebook.video_id"
    assert meta.uploads == 0


class StreamSpy(httpx.AsyncBaseTransport):
    def __init__(self, meta: Meta) -> None:
        self.meta = meta
        self.chunks: list[int] = []
        self.content_length = ""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == UPLOAD:
            self.content_length = request.headers.get("Content-Length", "")
            async for chunk in request.stream:  # type: ignore[union-attr]
                self.chunks.append(len(chunk))
        else:
            await request.aread()
        return self.meta.handle(request)


async def test_the_upload_streams_in_blocks_without_loading_the_whole_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(self: Path) -> bytes:
        raise AssertionError("read_bytes materializa o arquivo inteiro")

    monkeypatch.setattr(Path, "read_bytes", forbidden)
    size = 2_500_000
    spy = StreamSpy(Meta())

    await _publisher().upload(_pub(tmp_path / "big.mp4", size=size), _ctx(spy, []))

    assert spy.content_length == str(size)
    assert sum(spy.chunks) == size
    assert len(spy.chunks) > 1
    assert max(spy.chunks) <= fb_module.STREAM_BLOCK_BYTES < size

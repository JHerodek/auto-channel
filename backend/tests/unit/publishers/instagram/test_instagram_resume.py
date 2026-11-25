"""Instagram (F5-T20): retomada idempotente, ids validados e envio por stream. Sem rede real."""

import dataclasses
from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import PublicationInput, UploadContext, VideoInfo
from autochannel.publishers.instagram import publisher as ig_module
from autochannel.publishers.instagram.publisher import InstagramPublisher
from autochannel.publishers.meta.common import STREAM_BLOCK_BYTES
from autochannel.publishers.temp_url import FakeTunnelProvider

STUB_TOKEN = "test-token-0000"  # noqa: S105 (valor inventado)
UPLOAD = "rupload.facebook.com"
LOGIN = "business_login_for_instagram"
IG_ID = "1784"
CONTAINER = "111"
MEDIA = "999"


class Meta:
    """Meta simulada com falhas programáveis. Registra as chamadas."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.status_code = "FINISHED"
        self.publish_failures: list[int] = []  # status a devolver antes de aceitar
        self.container_body: dict[str, Any] = {
            "id": CONTAINER,
            "uri": f"https://{UPLOAD}/ig-api-upload/v21.0/{CONTAINER}",
        }
        self.media_body: dict[str, Any] = {"id": MEDIA}
        self.error_body: dict[str, Any] | None = None

    @property
    def uploads(self) -> int:
        return sum(1 for call in self.calls if "ig-api-upload" in call)

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.calls.append(f"{request.method} {path}")
        if self.error_body is not None and request.url.host != UPLOAD:
            return httpx.Response(400, json=self.error_body)
        if request.url.host == UPLOAD:
            return httpx.Response(200, json={"success": True})
        if request.method == "POST" and path.endswith("/media_publish"):
            if self.publish_failures:
                return httpx.Response(self.publish_failures.pop(0))
            return httpx.Response(200, json=self.media_body)
        if request.method == "POST" and path.endswith("/media"):
            return httpx.Response(200, json=self.container_body)
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": self.status_code})
        raise AssertionError(f"chamada inesperada: {request.method} {request.url}")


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
        video_path=path, title="Sono", description="", tags=[], caption="Dormir", video_info=info
    )


def _publisher(**kwargs: Any) -> InstagramPublisher:
    return InstagramPublisher(login_type=LOGIN, ig_user_id=IG_ID, poll_interval_s=0, **kwargs)


async def test_a_processing_timeout_retry_does_not_resend_the_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ig_module, "POLL_ATTEMPTS", 2)
    meta = Meta()
    saved: list[dict[str, Any]] = []
    meta.status_code = "IN_PROGRESS"
    pub = _pub(tmp_path / "a.mp4")

    with pytest.raises(RetryableError) as info:
        await _publisher().upload(pub, _ctx(httpx.MockTransport(meta.handle), saved))
    assert info.value.code == "instagram.processing_timeout"
    assert saved[-1]["bytes_sent"] == 1000

    meta.status_code = "FINISHED"
    result = await _publisher().upload(
        pub, _ctx(httpx.MockTransport(meta.handle), [], resume=saved[-1])
    )

    assert result.external_id == MEDIA
    assert meta.uploads == 1  # os bytes foram uma vez só


@pytest.mark.parametrize("failure", [429, 503])
async def test_media_publish_failure_retries_without_resending_the_bytes(
    tmp_path: Path, failure: int
) -> None:
    meta = Meta()
    saved: list[dict[str, Any]] = []
    meta.publish_failures = [failure]
    pub = _pub(tmp_path / "a.mp4")

    with pytest.raises(RetryableError):
        await _publisher().upload(pub, _ctx(httpx.MockTransport(meta.handle), saved))
    assert saved[-1]["publishing"] is True

    result = await _publisher().upload(
        pub, _ctx(httpx.MockTransport(meta.handle), [], resume=saved[-1])
    )

    assert result.external_id == MEDIA
    assert meta.uploads == 1
    assert meta.calls.count(f"POST /v21.0/{IG_ID}/media") == 1


async def test_media_id_is_saved_and_returned_and_a_resume_with_it_does_nothing(
    tmp_path: Path,
) -> None:
    meta = Meta()
    saved: list[dict[str, Any]] = []
    pub = _pub(tmp_path / "a.mp4")

    result = await _publisher().upload(pub, _ctx(httpx.MockTransport(meta.handle), saved))
    assert result.external_id == MEDIA
    assert saved[-1]["media_id"] == MEDIA

    calls_before = len(meta.calls)
    again = await _publisher().upload(
        pub, _ctx(httpx.MockTransport(meta.handle), [], resume=saved[-1])
    )
    assert again.external_id == MEDIA
    assert len(meta.calls) == calls_before  # nenhuma chamada: já estava publicado


async def test_public_url_path_saves_state_and_a_retry_does_not_duplicate_the_reel(
    tmp_path: Path,
) -> None:
    meta = Meta()
    saved: list[dict[str, Any]] = []
    meta.publish_failures = [503]
    pub = _pub(tmp_path / "reel.mp4")
    publisher = _publisher(tunnel=FakeTunnelProvider(), storage_root=tmp_path)

    with pytest.raises(RetryableError):
        await publisher.upload(pub, _ctx(httpx.MockTransport(meta.handle), saved))
    assert saved[-1]["container_id"] == CONTAINER
    assert saved[-1]["publishing"] is True

    result = await publisher.upload(
        pub, _ctx(httpx.MockTransport(meta.handle), [], resume=saved[-1])
    )

    assert result.external_id == MEDIA
    assert meta.calls.count(f"POST /v21.0/{IG_ID}/media") == 1  # um contêiner só
    assert meta.calls.count(f"POST /v21.0/{IG_ID}/media_publish") == 2  # a 1ª falhou


async def test_public_url_refuses_a_file_outside_the_storage_root(tmp_path: Path) -> None:
    root = tmp_path / "storage"
    root.mkdir()
    outside = _pub(tmp_path / "outside.mp4")
    publisher = _publisher(tunnel=FakeTunnelProvider(), storage_root=root)

    with pytest.raises(PermanentError) as info:
        await publisher.upload(outside, _ctx(httpx.MockTransport(Meta().handle), []))
    assert info.value.code == "instagram.public_url"


@pytest.mark.parametrize("bad", ["1/../me", "abc", "1?x=2", ""])
async def test_malformed_ids_from_meta_are_refused(tmp_path: Path, bad: str) -> None:
    meta = Meta()
    meta.container_body = {"id": bad, "uri": f"https://{UPLOAD}/ig-api-upload/v21.0/x"}

    with pytest.raises(PermanentError) as info:
        await _publisher().upload(
            _pub(tmp_path / "a.mp4"), _ctx(httpx.MockTransport(meta.handle), [])
        )
    assert info.value.code == "instagram.container_id"
    assert meta.uploads == 0


async def test_malformed_media_id_is_refused(tmp_path: Path) -> None:
    meta = Meta()
    meta.media_body = {"id": "9/../x"}

    with pytest.raises(PermanentError) as info:
        await _publisher().upload(
            _pub(tmp_path / "a.mp4"), _ctx(httpx.MockTransport(meta.handle), [])
        )
    assert info.value.code == "instagram.media_id"


async def test_malformed_resume_container_or_user_id_is_refused_before_any_request(
    tmp_path: Path,
) -> None:
    meta = Meta()
    pub = _pub(tmp_path / "a.mp4")
    ctx = _ctx(httpx.MockTransport(meta.handle), [], resume={"container_id": "../x"})
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(pub, ctx)
    assert info.value.code == "instagram.container_id"

    bad_user = InstagramPublisher(login_type=LOGIN, ig_user_id="me/../x", poll_interval_s=0)
    with pytest.raises(PermanentError) as info:
        await bad_user.upload(pub, _ctx(httpx.MockTransport(meta.handle), []))
    assert info.value.code == "instagram.ig_user_id"
    assert meta.calls == []


@pytest.mark.parametrize("body", [{}, {"id": CONTAINER}, {"uri": "https://x"}])
async def test_container_response_without_fields_is_a_permanent_response_error(
    tmp_path: Path, body: dict[str, Any]
) -> None:
    meta = Meta()
    meta.container_body = body
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(
            _pub(tmp_path / "a.mp4"), _ctx(httpx.MockTransport(meta.handle), [])
        )
    assert info.value.code == "instagram.response"


async def test_publish_response_without_id_is_a_permanent_response_error(tmp_path: Path) -> None:
    meta = Meta()
    meta.media_body = {}
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(
            _pub(tmp_path / "a.mp4"), _ctx(httpx.MockTransport(meta.handle), [])
        )
    assert info.value.code == "instagram.response"


@pytest.mark.parametrize("code", [4, 17, 613])
async def test_rate_limit_codes_are_retryable(tmp_path: Path, code: int) -> None:
    meta = Meta()
    meta.error_body = {"error": {"code": code, "message": "raw english text"}}
    with pytest.raises(RetryableError) as info:
        await _publisher().upload(
            _pub(tmp_path / "a.mp4"), _ctx(httpx.MockTransport(meta.handle), [])
        )
    assert info.value.code == "instagram.rate_limited"
    assert "raw english text" not in str(info.value)


async def test_expired_token_code_190_is_permanent_with_the_reconnect_action(
    tmp_path: Path,
) -> None:
    meta = Meta()
    meta.error_body = {"error": {"code": 190, "message": "raw english text"}}
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(
            _pub(tmp_path / "a.mp4"), _ctx(httpx.MockTransport(meta.handle), [])
        )
    assert "reconecte" in str(info.value)
    assert "raw english text" not in str(info.value)


class StreamSpy(httpx.AsyncBaseTransport):
    """Consome o corpo do upload em blocos, sem juntar: mede o maior bloco e o Content-Length."""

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
    path = tmp_path / "big.mp4"
    path.write_bytes(b"\x01" * size)
    pub = PublicationInput(
        video_path=path,
        title="Sono",
        description="",
        tags=[],
        caption="Dormir",
        video_info=VideoInfo(size_bytes=size, duration_s=20.0, width=1080, height=1920),
    )
    spy = StreamSpy(Meta())

    await _publisher().upload(pub, _ctx(spy, []))

    assert spy.content_length == str(size)
    assert sum(spy.chunks) == size
    assert len(spy.chunks) > 1
    assert max(spy.chunks) <= STREAM_BLOCK_BYTES < size


async def test_public_url_uses_the_storage_root_sent_by_the_pipeline(tmp_path: Path) -> None:
    # O registro não conhece a raiz: ela chega na publicação, e arquivo fora dela é recusado.
    root = tmp_path / "storage"
    root.mkdir()
    outside = dataclasses.replace(_pub(tmp_path / "outside.mp4"), storage_root=root)
    publisher = _publisher(tunnel=FakeTunnelProvider())

    with pytest.raises(PermanentError) as info:
        await publisher.upload(outside, _ctx(httpx.MockTransport(Meta().handle), []))
    assert info.value.code == "instagram.public_url"

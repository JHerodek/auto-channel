"""Instagram Reels (F5-T05) com a Meta simulada por `MockTransport`. Sem rede real."""

from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import PublicationInput, UploadContext, VideoInfo
from autochannel.publishers.instagram.errors import status_error_message, user_message
from autochannel.publishers.instagram.publisher import InstagramPublisher

STUB_TOKEN = "test-token-0000"  # noqa: S105 (valor inventado)
GRAPH = "graph.facebook.com"
UPLOAD = "rupload.facebook.com"
LOGIN = "business_login_for_instagram"


class FakeMeta:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.upload_fail_once = False
        self.final_status = "FINISHED"
        self.uploads: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host in {GRAPH, UPLOAD}, request.url
        path = request.url.path
        self.calls.append(f"{request.method} {path}")
        if request.method == "POST" and path.endswith("/media") and "media_publish" not in path:
            return httpx.Response(
                200, json={"id": "cont-1", "uri": f"https://{UPLOAD}/ig-api-upload/v21.0/cont-1"}
            )
        if request.url.host == UPLOAD:
            self.uploads.append(request)
            if self.upload_fail_once:
                self.upload_fail_once = False
                return httpx.Response(503)
            return httpx.Response(200, json={"success": True})
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": self.final_status, "status": "boom"})
        if path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "media-9"})
        raise AssertionError(f"chamada inesperada: {request.method} {request.url}")


def _ctx(
    meta: FakeMeta, saved: list[dict[str, Any]], resume: dict[str, Any] | None = None
) -> UploadContext:
    async def save(state: dict[str, Any]) -> None:
        saved.append(dict(state))

    return UploadContext(
        access_token=STUB_TOKEN,
        save_state=save,
        resume_state=resume,
        transport=httpx.MockTransport(meta.handle),
    )


def _pub(
    path: Path, duration: float = 20.0, width: int = 1080, height: int = 1920
) -> PublicationInput:
    path.write_bytes(b"\x00\x01" * 500)
    info = VideoInfo(size_bytes=1000, duration_s=duration, width=width, height=height)
    return PublicationInput(
        video_path=path,
        title="Sono",
        description="",
        tags=[],
        caption="Dormir melhor #sono",
        video_info=info,
    )


def _publisher() -> InstagramPublisher:
    return InstagramPublisher(login_type=LOGIN, ig_user_id="ig-1", poll_interval_s=0)


async def test_happy_path_creates_uploads_waits_and_publishes(tmp_path: Path) -> None:
    meta = FakeMeta()
    saved: list[dict[str, Any]] = []

    result = await _publisher().upload(_pub(tmp_path / "reel.mp4"), _ctx(meta, saved))

    assert result.external_id == "media-9"
    assert meta.calls == [
        "POST /v21.0/ig-1/media",
        "POST /ig-api-upload/v21.0/cont-1",
        "GET /v21.0/cont-1",
        "POST /v21.0/ig-1/media_publish",
    ]
    upload = meta.uploads[0]
    assert upload.headers["Authorization"] == f"OAuth {STUB_TOKEN}"
    assert upload.headers["offset"] == "0"
    assert upload.headers["file_size"] == str(len(upload.content))
    assert saved[0]["container_id"] == "cont-1"  # gravado antes dos bytes


async def test_failed_upload_is_retryable_and_the_resume_keeps_the_container(
    tmp_path: Path,
) -> None:
    meta = FakeMeta()
    meta.upload_fail_once = True
    saved: list[dict[str, Any]] = []
    path = tmp_path / "reel.mp4"

    with pytest.raises(RetryableError):
        await _publisher().upload(_pub(path), _ctx(meta, saved))
    resumed = await _publisher().upload(_pub(path), _ctx(meta, [], resume=saved[-1]))

    assert resumed.external_id == "media-9"
    assert meta.calls.count("POST /v21.0/ig-1/media") == 1  # o contêiner não foi refeito


async def test_error_status_fails_with_the_meta_message(tmp_path: Path) -> None:
    meta = FakeMeta()
    meta.final_status = "ERROR"

    with pytest.raises(PermanentError) as info:
        await _publisher().upload(_pub(tmp_path / "reel.mp4"), _ctx(meta, []))

    assert info.value.code == "instagram.processing_failed"
    assert "falhou" in str(info.value)


def test_login_type_has_no_default() -> None:
    with pytest.raises(TypeError):
        InstagramPublisher(ig_user_id="ig-1")  # type: ignore[call-arg]


def test_unknown_login_type_is_refused() -> None:
    with pytest.raises(PermanentError):
        InstagramPublisher(login_type="outro", ig_user_id="ig-1")


async def test_validate_checks_duration_orientation_and_caption(tmp_path: Path) -> None:
    publisher = _publisher()
    path = tmp_path / "reel.mp4"

    assert await publisher.validate(_pub(path)) == []
    assert await publisher.validate(_pub(path, duration=2)) == ["duration_out_of_range"]
    assert await publisher.validate(_pub(path, width=1920, height=1080)) == ["aspect_not_vertical"]
    long_caption = _pub(path)
    long_caption = PublicationInput(**{**long_caption.__dict__, "caption": "a" * 2201})
    assert await publisher.validate(long_caption) == ["caption_too_long"]


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ({"error": {"code": 190, "message": "x"}}, "reconecte a conta"),
        ({"error": {"code": 200, "message": "x"}}, "revisão da Meta"),
        ({"error": {"code": 4, "message": "x"}}, "tentada de novo"),
        ({"error": {"code": 999, "message": "algo"}}, "algo"),
        ({}, "recusou a publicação"),
    ],
)
def test_meta_errors_become_actionable_messages(body: dict[str, Any], expected: str) -> None:
    assert expected in user_message(body)


def test_status_error_mentions_the_failure() -> None:
    assert "falhou" in status_error_message({"status": "bad codec"})


async def test_retry_after_a_publish_that_reached_meta_does_not_publish_twice(
    tmp_path: Path,
) -> None:
    publishes: list[int] = []
    container = {"status": "FINISHED"}

    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == UPLOAD:
            return httpx.Response(200, json={"success": True})
        if request.method == "POST" and path.endswith("/media_publish"):
            publishes.append(1)
            container["status"] = "PUBLISHED"  # a Meta publicou...
            return httpx.Response(503)  # ...e a resposta se perdeu na rede
        if request.method == "POST" and path.endswith("/media"):
            return httpx.Response(
                200, json={"id": "cont-1", "uri": f"https://{UPLOAD}/ig-api-upload/v21.0/cont-1"}
            )
        if request.method == "GET":
            return httpx.Response(200, json={"status_code": container["status"]})
        raise AssertionError(f"chamada inesperada: {request.method} {request.url}")

    saved: list[dict[str, Any]] = []

    async def save(state: dict[str, Any]) -> None:
        saved.append(dict(state))

    def ctx(resume: dict[str, Any] | None) -> UploadContext:
        return UploadContext(
            access_token=STUB_TOKEN,
            save_state=save,
            resume_state=resume,
            transport=httpx.MockTransport(handle),
        )

    publisher, pub = _publisher(), _pub(tmp_path / "a.mp4")
    with pytest.raises(RetryableError):
        await publisher.upload(pub, ctx(None))
    assert saved[-1]["publishing"] is True

    result = await publisher.upload(pub, ctx(saved[-1]))
    assert result.external_id == "cont-1"
    assert publishes == [1]  # só uma publicação chegou à Meta

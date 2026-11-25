"""Publicador do Facebook (F5-T07) com a Meta simulada por `MockTransport`. Sem rede real."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError, RetryableError
from autochannel.publishers.base import PublicationInput, UploadContext, VideoInfo
from autochannel.publishers.facebook.publisher import MIN_SCHEDULE_AHEAD, FacebookPublisher

STUB_TOKEN = "test-token-0000"  # noqa: S105 (valor inventado)
PAGE_ID = "123456"
NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
GRAPH = "graph.facebook.com"
UPLOAD = "rupload.facebook.com"


class FakeMeta:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.forms: list[dict[str, str]] = []
        self.upload_fail_once = False
        self.final_video_status = "ready"

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host in {GRAPH, UPLOAD}, request.url
        path = request.url.path
        self.calls.append(f"{request.method} {path}")
        if request.url.host == UPLOAD:
            if self.upload_fail_once:
                self.upload_fail_once = False
                return httpx.Response(503)
            return httpx.Response(200, json={"success": True})
        if request.method == "POST" and path.endswith("/video_reels"):
            form = dict(httpx.QueryParams(request.content.decode()))
            self.forms.append(form)
            if form.get("upload_phase") == "start":
                return httpx.Response(
                    200,
                    json={"video_id": "987654", "upload_url": f"https://{UPLOAD}/fb/987654"},
                )
            return httpx.Response(200, json={"success": True})
        if request.method == "GET":
            return httpx.Response(200, json={"status": {"video_status": self.final_video_status}})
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
    path: Path,
    *,
    duration: float = 20.0,
    width: int = 1080,
    height: int = 1920,
    publish_at: datetime | None = None,
    page_id: str = PAGE_ID,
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
        publish_at=publish_at,
        external_account_id=page_id,
    )


def _publisher() -> FacebookPublisher:
    return FacebookPublisher(poll_interval_s=0.0, clock=lambda: NOW)


async def test_happy_path_starts_uploads_and_publishes(tmp_path: Path) -> None:
    meta = FakeMeta()
    saved: list[dict[str, Any]] = []
    result = await _publisher().upload(_pub(tmp_path / "a.mp4"), _ctx(meta, saved))

    assert meta.calls == [
        f"POST /v21.0/{PAGE_ID}/video_reels",
        "POST /fb/987654",
        f"POST /v21.0/{PAGE_ID}/video_reels",
    ]
    assert meta.forms[0] == {"upload_phase": "start"}
    assert meta.forms[1]["upload_phase"] == "finish"
    assert meta.forms[1]["video_state"] == "PUBLISHED"
    assert result.external_id == "987654"
    assert saved[0]["video_id"] == "987654"  # estado gravado antes dos bytes


async def test_scheduling_sends_utc_unix_time_and_scheduled_state(tmp_path: Path) -> None:
    meta = FakeMeta()
    saved: list[dict[str, Any]] = []
    when = NOW + timedelta(hours=2)
    pub = _pub(tmp_path / "a.mp4", publish_at=when)
    await _publisher().upload(pub, _ctx(meta, saved))

    finish = meta.forms[1]
    assert finish["video_state"] == "SCHEDULED"
    assert finish["scheduled_publish_time"] == str(int(when.timestamp()))


async def test_schedule_is_accepted_with_a_non_utc_offset(tmp_path: Path) -> None:
    meta = FakeMeta()
    saved: list[dict[str, Any]] = []
    local = (NOW + timedelta(hours=2)).astimezone(datetime.now().astimezone().tzinfo)
    pub = _pub(tmp_path / "a.mp4", publish_at=local)
    await _publisher().upload(pub, _ctx(meta, saved))
    assert meta.forms[1]["scheduled_publish_time"] == str(
        int((NOW + timedelta(hours=2)).timestamp())
    )


async def test_failed_bytes_are_retryable_and_resume_keeps_the_video_id(tmp_path: Path) -> None:
    meta = FakeMeta()
    saved: list[dict[str, Any]] = []
    meta.upload_fail_once = True
    publisher, pub = _publisher(), _pub(tmp_path / "a.mp4")
    with pytest.raises(RetryableError):
        await publisher.upload(pub, _ctx(meta, saved))

    resume = saved[0]
    meta.calls.clear()
    meta.forms.clear()
    await publisher.upload(pub, _ctx(meta, saved, resume=resume))
    # na retomada não cria outro vídeo: só reenvia os bytes e finaliza
    assert meta.calls[0] == "POST /fb/987654"
    assert f"POST /v21.0/{PAGE_ID}/video_reels" in meta.calls


async def test_missing_page_is_permanent(tmp_path: Path) -> None:
    pub = _pub(tmp_path / "a.mp4", page_id="")
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(pub, _ctx(FakeMeta(), []))
    assert info.value.code == "facebook.page_missing"


async def test_status_maps_ready_error_and_processing(tmp_path: Path) -> None:
    meta = FakeMeta()
    publisher = _publisher()
    ctx = _ctx(meta, [])
    assert (await publisher.status("987654", ctx)).state == "done"
    meta.final_video_status = "error"
    assert (await publisher.status("987654", ctx)).state == "failed"
    meta.final_video_status = "processing"
    assert (await publisher.status("987654", ctx)).state == "processing"


async def test_validate_checks_duration_orientation_and_schedule(tmp_path: Path) -> None:
    publisher = _publisher()
    ok = _pub(tmp_path / "a.mp4")
    assert await publisher.validate(ok) == []
    assert await publisher.validate(_pub(tmp_path / "b.mp4", duration=2.0)) == [
        "duration_out_of_range"
    ]
    assert await publisher.validate(_pub(tmp_path / "c.mp4", width=1920, height=1080)) == [
        "aspect_not_vertical"
    ]
    too_soon = _pub(tmp_path / "d.mp4", publish_at=NOW + timedelta(minutes=5))
    assert await publisher.validate(too_soon) == []  # sobe até o mínimo da Meta no envio
    too_far = _pub(tmp_path / "e.mp4", publish_at=NOW + timedelta(days=90))
    assert await publisher.validate(too_far) == ["schedule_out_of_range"]
    in_window = _pub(tmp_path / "f.mp4", publish_at=NOW + timedelta(days=1))
    assert await publisher.validate(in_window) == []


@pytest.mark.parametrize(
    "bad_url",
    [
        "https://rupload.facebook.com.evil.example/fb/987654",
        "http://rupload.facebook.com/fb/987654",
        "https://evil.example/fb/987654",
    ],
)
async def test_upload_url_outside_meta_is_refused_before_sending_bytes(
    tmp_path: Path, bad_url: str
) -> None:
    class BadStart(FakeMeta):
        def handle(self, request: httpx.Request) -> httpx.Response:
            if request.url.host == GRAPH and request.url.path.endswith("/video_reels"):
                return httpx.Response(200, json={"video_id": "987654", "upload_url": bad_url})
            raise AssertionError(f"não deveria chamar {request.url}")

    with pytest.raises(PermanentError) as info:
        await _publisher().upload(_pub(tmp_path / "a.mp4"), _ctx(BadStart(), []))
    assert info.value.code == "facebook.upload_uri"


@pytest.mark.parametrize("bad_id", ["123?x=1#", "../me/feed", "abc"])
async def test_malformed_page_id_is_refused_before_any_request(tmp_path: Path, bad_id: str) -> None:
    meta = FakeMeta()
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(_pub(tmp_path / "a.mp4", page_id=bad_id), _ctx(meta, []))
    assert info.value.code == "facebook.page_id"
    assert meta.calls == []


async def test_naive_schedule_is_refused(tmp_path: Path) -> None:
    naive = datetime(2026, 11, 25, 12, 0)  # sem fuso
    problems = await _publisher().validate(_pub(tmp_path / "a.mp4", publish_at=naive))
    assert problems == ["schedule_out_of_range"]


async def test_too_far_schedule_stops_before_uploading(tmp_path: Path) -> None:
    meta = FakeMeta()
    pub = _pub(tmp_path / "a.mp4", publish_at=NOW + timedelta(days=90))
    with pytest.raises(PermanentError) as info:
        await _publisher().upload(pub, _ctx(meta, []))
    assert info.value.code == "facebook.schedule_out_of_range"
    assert meta.calls == []  # nada foi enviado nem criado


async def test_schedule_closer_than_the_minimum_moves_up_instead_of_failing(
    tmp_path: Path,
) -> None:
    # Um job atrasado ou um retry caiu a 5 min do horário: antes perdia o agendamento de vez.
    meta = FakeMeta()
    pub = _pub(tmp_path / "a.mp4", publish_at=NOW + timedelta(minutes=5))

    await _publisher().upload(pub, _ctx(meta, []))

    finish = meta.forms[1]
    assert finish["video_state"] == "SCHEDULED"
    sent = int(finish["scheduled_publish_time"])
    earliest = NOW + MIN_SCHEDULE_AHEAD
    assert sent >= int(earliest.timestamp())  # dentro da janela da Meta
    assert sent <= int((earliest + timedelta(minutes=2)).timestamp())  # perto do pedido
    assert sent > int((NOW + timedelta(minutes=5)).timestamp())  # nunca antes do pedido


async def test_only_meta_hosts_are_contacted(tmp_path: Path) -> None:
    meta = FakeMeta()
    saved: list[dict[str, Any]] = []
    await _publisher().upload(_pub(tmp_path / "a.mp4"), _ctx(meta, saved))
    assert all(call.startswith(("POST /", "GET /")) for call in meta.calls)

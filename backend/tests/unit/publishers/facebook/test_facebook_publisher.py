"""Publicador do Facebook (Página, F5-T07) com a Meta simulada por `MockTransport`."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import RetryableError
from autochannel.publishers.base import PublicationInput, UploadContext, VideoInfo
from autochannel.publishers.facebook.publisher import FacebookPublisher

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=UTC)
PAGE = "page-1"
SIZE = 2_000


class FakeFacebook:
    def __init__(self) -> None:
        self.phases: list[dict[str, str]] = []
        self.fail_transfer_once_at: int | None = None

    def handle(self, request: httpx.Request) -> httpx.Response:
        assert request.url.host in {"graph-video.facebook.com", "graph.facebook.com"}, request.url
        if request.method == "POST":
            text = request.content.decode("latin-1")
            if "multipart" in request.headers.get("content-type", ""):
                phase = dict(_field.split("=", 1) for _field in _form_fields(text))
            else:
                phase = dict(httpx.QueryParams(text))
            if phase.get("upload_phase") == "transfer":
                start = int(phase["start_offset"])
                if self.fail_transfer_once_at == start:
                    self.fail_transfer_once_at = None
                    return httpx.Response(503)
                self.phases.append({"phase": "transfer", "start": str(start)})
                end = min(start + 800, SIZE)
                return httpx.Response(
                    200, json={"start_offset": str(end), "end_offset": str(min(end + 800, SIZE))}
                )
            self.phases.append(phase)
            if phase.get("upload_phase") == "start":
                return httpx.Response(
                    200,
                    json={
                        "video_id": "vid-1",
                        "upload_session_id": "sess-1",
                        "start_offset": "0",
                        "end_offset": "800",
                    },
                )
            return httpx.Response(200, json={"success": True})
        return httpx.Response(200, json={"status": {"video_status": "ready"}})


def _form_fields(body: str) -> list[str]:
    # Corpo multipart: os campos de texto estão entre os separadores; basta achar os "nome=valor".
    fields = []
    for name in (
        "upload_phase",
        "upload_session_id",
        "start_offset",
        "title",
        "description",
        "published",
        "video_state",
        "scheduled_publish_time",
        "file_size",
    ):
        marker = f'name="{name}"\r\n\r\n'
        if marker in body:
            value = body.split(marker, 1)[1].split("\r\n", 1)[0]
            fields.append(f"{name}={value}")
    return fields


def _ctx(
    fake: FakeFacebook, saved: list[dict[str, Any]], resume: dict[str, Any] | None = None
) -> UploadContext:
    async def save(state: dict[str, Any]) -> None:
        saved.append(dict(state))

    return UploadContext(
        access_token="test-token-0000",  # noqa: S106
        save_state=save,
        resume_state=resume,
        transport=httpx.MockTransport(fake.handle),
    )


def _pub(path: Path, publish_at: datetime | None = None) -> PublicationInput:
    path.write_bytes(b"\x02" * SIZE)
    info = VideoInfo(size_bytes=SIZE, duration_s=30.0, width=1080, height=1920)
    return PublicationInput(
        video_path=path,
        title="Sono",
        description="Dormir melhor",
        tags=[],
        caption="Dormir melhor",
        video_info=info,
        publish_at=publish_at,
        external_account_id=PAGE,
    )


async def test_start_transfer_finish_in_order_and_published_now(tmp_path: Path) -> None:
    fake = FakeFacebook()
    result = await FacebookPublisher(clock=lambda: NOW).upload(
        _pub(tmp_path / "reel.mp4"), _ctx(fake, [])
    )

    assert result.external_id == "vid-1"
    assert fake.phases[0]["upload_phase"] == "start"
    assert fake.phases[-1].get("upload_phase") == "finish"
    assert any(p.get("published") == "true" for p in fake.phases)


async def test_a_scheduled_post_is_native_and_sent_in_utc_unix_time(tmp_path: Path) -> None:
    fake = FakeFacebook()
    when = NOW + timedelta(days=2)

    await FacebookPublisher(clock=lambda: NOW).upload(
        _pub(tmp_path / "reel.mp4", when), _ctx(fake, [])
    )

    finish = fake.phases[-1]
    assert finish["published"] == "false"
    assert finish["video_state"] == "SCHEDULED"
    assert finish["scheduled_publish_time"] == str(int(when.timestamp()))


async def test_a_failed_transfer_resumes_from_the_saved_offset(tmp_path: Path) -> None:
    fake = FakeFacebook()
    fake.fail_transfer_once_at = 800
    saved: list[dict[str, Any]] = []
    path = tmp_path / "reel.mp4"

    with pytest.raises(RetryableError):
        await FacebookPublisher(clock=lambda: NOW).upload(_pub(path), _ctx(fake, saved))
    assert saved[-1]["offset"] == 800

    await FacebookPublisher(clock=lambda: NOW).upload(_pub(path), _ctx(fake, [], resume=saved[-1]))

    starts = [p for p in fake.phases if p.get("phase") == "transfer"]
    assert next(p["start"] for p in starts) == "0"
    assert all(p["start"] != "0" for p in starts[1:])  # retomou do offset, não do zero


async def test_schedule_outside_the_allowed_window_is_flagged(tmp_path: Path) -> None:
    publisher = FacebookPublisher(clock=lambda: NOW)
    too_soon = await publisher.validate(_pub(tmp_path / "a.mp4", NOW + timedelta(minutes=2)))
    too_far = await publisher.validate(_pub(tmp_path / "b.mp4", NOW + timedelta(days=60)))
    fine = await publisher.validate(_pub(tmp_path / "c.mp4", NOW + timedelta(days=3)))

    assert too_soon == ["schedule_out_of_range"]
    assert too_far == ["schedule_out_of_range"]
    assert fine == []


async def test_landscape_video_is_flagged(tmp_path: Path) -> None:
    pub = _pub(tmp_path / "wide.mp4")
    wide = PublicationInput(**{**pub.__dict__, "video_info": VideoInfo(SIZE, 30.0, 1920, 1080)})

    assert await FacebookPublisher(clock=lambda: NOW).validate(wide) == ["aspect_not_vertical"]


@pytest.mark.parametrize(
    ("code", "fragment"),
    [(190, "reconecte o Facebook"), (200, "revisão do app"), (4, "tentada de novo")],
)
def test_error_messages_are_actionable(code: int, fragment: str) -> None:
    from autochannel.publishers.facebook.errors import user_message

    assert fragment in user_message({"error": {"code": code, "message": "x"}})

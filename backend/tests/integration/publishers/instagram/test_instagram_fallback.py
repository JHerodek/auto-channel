"""Fallback do Instagram por URL temporária (F5-T06 passo 3): o túnel abre antes e fecha sempre."""

from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.publishers.base import PublicationInput, UploadContext, VideoInfo
from autochannel.publishers.instagram.publisher import InstagramPublisher
from autochannel.publishers.temp_url import FakeTunnelProvider

LOGIN = "business_login_for_instagram"


class RecordingTunnel(FakeTunnelProvider):
    def __init__(self, events: list[str]) -> None:
        super().__init__()
        self.events = events

    async def open(self, local_port: int) -> str:
        self.events.append("open")
        return await super().open(local_port)

    async def close(self) -> None:
        self.events.append("close")
        await super().close()


def _meta(events: list[str], final_status: str, sent: list[dict[str, Any]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "graph.facebook.com", request.url
        if request.method == "POST" and request.url.path.endswith("/media"):
            events.append("media")
            sent.append(dict(httpx.QueryParams(request.content.decode())))
            return httpx.Response(200, json={"id": "cont-7"})
        if request.method == "GET":
            events.append("status")
            return httpx.Response(200, json={"status_code": final_status})
        events.append("publish")
        return httpx.Response(200, json={"id": "media-7"})

    return httpx.MockTransport(handler)


def _pub(path: Path) -> PublicationInput:
    path.write_bytes(b"\x00" * 64)
    info = VideoInfo(size_bytes=64, duration_s=20.0, width=1080, height=1920)
    return PublicationInput(
        video_path=path, title="Sono", description="", tags=[], caption="Dormir", video_info=info
    )


async def test_the_tunnel_opens_before_the_container_and_closes_after_publishing(
    tmp_path: Path,
) -> None:
    events: list[str] = []
    sent: list[dict[str, Any]] = []
    tunnel = RecordingTunnel(events)
    ctx = UploadContext(
        access_token="test-token-0000",  # noqa: S106
        save_state=_noop,
        transport=_meta(events, "FINISHED", sent),
    )
    publisher = InstagramPublisher(
        login_type=LOGIN, ig_user_id="ig-1", poll_interval_s=0, tunnel=tunnel
    )

    result = await publisher.upload(_pub(tmp_path / "reel.mp4"), ctx)

    assert result.external_id == "media-7"
    assert events == ["open", "media", "status", "publish", "close"]
    assert sent[0]["video_url"].startswith("https://example.invalid/")
    assert sent[0]["video_url"].endswith("/reel.mp4")


async def test_the_tunnel_still_closes_when_processing_fails(tmp_path: Path) -> None:
    events: list[str] = []
    tunnel = RecordingTunnel(events)
    ctx = UploadContext(
        access_token="test-token-0000",  # noqa: S106
        save_state=_noop,
        transport=_meta(events, "ERROR", []),
    )
    publisher = InstagramPublisher(
        login_type=LOGIN, ig_user_id="ig-1", poll_interval_s=0, tunnel=tunnel
    )

    with pytest.raises(PermanentError):
        await publisher.upload(_pub(tmp_path / "reel.mp4"), ctx)

    assert events[0] == "open"
    assert events[-1] == "close"
    assert "publish" not in events


async def _noop(state: dict[str, Any]) -> None:
    return None

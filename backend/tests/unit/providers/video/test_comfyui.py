"""ComfyUI (F3-T24): URL permitida, marcadores do workflow e ciclo com servidor simulado."""

import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.domain.errors import DomainError
from autochannel.providers.video.comfyui import (
    ComfyUIProvider,
    check_url,
    load_workflow,
    render_workflow,
)
from autochannel.providers.video.port import VideoGenRequest


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8188",
        "http://localhost:8188",
        "http://192.168.1.20:8188",
        "http://10.0.0.5:8188",
    ],
)
def test_local_and_private_addresses_are_accepted(url: str) -> None:
    assert check_url(url) == url


@pytest.mark.parametrize(
    "url", ["http://169.254.169.254", "http://evil.example", "ftp://127.0.0.1:8188"]
)
def test_other_hosts_are_refused_by_default(url: str) -> None:
    with pytest.raises(DomainError) as error:
        check_url(url)
    assert error.value.code == "comfy.url_not_allowed"


def test_remote_host_is_allowed_only_when_explicitly_enabled() -> None:
    assert check_url("http://evil.example", allow_remote=True) == "http://evil.example"


def test_markers_become_values_and_numbers_stay_numbers() -> None:
    workflow = load_workflow("wan22_5b_t2v@v1")
    rendered = render_workflow(
        workflow, {"prompt": "a lake", "width": 1280, "height": 720, "frames": 120, "seed": 7}
    )
    assert rendered["1"]["inputs"]["text"] == "a lake"
    assert rendered["3"]["inputs"]["width"] == 1280
    assert rendered["4"]["inputs"]["seed"] == 7


def test_missing_marker_value_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        render_workflow(load_workflow("wan22_5b_t2v@v1"), {"prompt": "x"})
    assert error.value.code == "comfy.missing_param"


def _server(calls: list[str], history_polls: list[dict[str, Any]]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        if request.url.path == "/prompt":
            body = json.loads(request.content)
            assert "client_id" in body
            return httpx.Response(200, json={"prompt_id": "pid-1"})
        if request.url.path.startswith("/history/"):
            return httpx.Response(200, json=history_polls.pop(0))
        if request.url.path == "/view":
            return httpx.Response(200, content=b"webm-bytes")
        return httpx.Response(200, json={})

    return httpx.MockTransport(handler)


async def test_full_cycle_submit_poll_download_and_cancel(tmp_path: Path) -> None:
    calls: list[str] = []
    done = {
        "pid-1": {
            "status": {"status_str": "success"},
            "outputs": {
                "9": {
                    "videos": [
                        {"filename": "autochannel_00001.webm", "subfolder": "", "type": "output"}
                    ]
                }
            },
        }
    }
    transport = _server(calls, history_polls=[{}, done, done])
    provider = ComfyUIProvider("http://127.0.0.1:8188", "wan22_5b_t2v@v1", transport=transport)
    req = VideoGenRequest(prompt="a lake", duration_s=3.0, width=1280, height=720)

    handle = await provider.submit(req)
    first = await provider.poll(handle)
    second = await provider.poll(handle)
    saved = await provider.download(handle, tmp_path / "clip.webm")
    await provider.cancel(handle)

    assert handle.operation_id == "pid-1"
    assert first.state == "running"
    assert second.state == "succeeded"
    assert saved.read_bytes() == b"webm-bytes"
    assert "POST /interrupt" in calls
    assert "POST /queue" in calls


async def test_server_error_is_reported_as_unavailable() -> None:
    from autochannel.providers.llm.errors import ProviderUnavailableError

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    provider = ComfyUIProvider(
        "http://127.0.0.1:8188", "wan22_5b_t2v@v1", transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderUnavailableError):
        await provider.submit(VideoGenRequest(prompt="a", duration_s=2, width=640, height=360))


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest",
        "http://169.254.10.1:8188",
        "http://[fe80::1]:8188",
        "http://[::ffff:169.254.169.254]",
        "http://[fd00:ec2::254]",
        "http://metadata.google.internal",
        "http://0.0.0.0:8188",
    ],
)
def test_metadata_and_link_local_are_refused_even_with_allow_remote(url: str) -> None:
    with pytest.raises(DomainError) as error:
        check_url(url, allow_remote=True)
    assert error.value.code == "comfy.url_not_allowed"


async def test_oversized_json_response_is_refused() -> None:
    import httpx

    from autochannel.providers.llm.errors import ProviderUnavailableError
    from autochannel.providers.video import comfyui

    big = b"{" + b" " * (comfyui.MAX_JSON_BYTES + 10) + b"}"
    provider = comfyui.ComfyUIProvider(
        "http://127.0.0.1:8188",
        "wan22_5b_t2v@v1",
        transport=httpx.MockTransport(lambda request: httpx.Response(200, content=big)),
    )
    from autochannel.providers.video.port import VideoGenHandle

    with pytest.raises(ProviderUnavailableError):
        await provider.poll(VideoGenHandle(provider="comfyui", operation_id="x"))

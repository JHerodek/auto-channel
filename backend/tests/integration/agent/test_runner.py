"""Runner do agente com servidor falso (`httpx.MockTransport`) e FFmpeg real de 1 s."""

import asyncio
import hashlib
import json
from pathlib import Path
from typing import Any

import httpx
import pytest

from autochannel.agent.client import AgentClient
from autochannel.agent.runner import AgentRunner
from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, verify
from autochannel.render.ffmpeg.run import run_checked

KEY = b"k" * 32
TOKEN = "acag_" + "t" * 43
JOB = "7d2a9c1e-0000-4000-8000-000000000001"
SEGMENT_ARGS = [
    "-y", "-hide_banner", "-loglevel", "error",
    "-i", "{input0}", "-t", "1", "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p", "{output}",
]  # fmt: skip


async def _make_clip(path: Path) -> bytes:
    await run_checked(
        ["-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
         "testsrc=size=320x240:rate=30:duration=1", "-pix_fmt", "yuv420p", str(path)],
        timeout_s=120,
    )  # fmt: skip
    return await asyncio.to_thread(path.read_bytes)


def _transport(args: list[str], clip: bytes, seen: dict[str, Any]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/api/v1/agents/lease"):
            return httpx.Response(200, json={
                "job_id": JOB, "type": "render.segment", "heartbeat_every_s": 15,
                "args": args,
                "inputs": [{"name": "input0", "url": "https://files.test/in0"}],
                "output": {"url": "https://files.test/out", "key": "render/p/j/output.mp4"},
                "expect": {"frame_count": 30, "segment_hash": "digest-1"},
            })  # fmt: skip
        if url == "https://files.test/in0":
            return httpx.Response(200, content=clip)
        if url == "https://files.test/out":
            seen["uploaded"] = request.content
            return httpx.Response(200)
        if url.endswith("/complete"):
            seen["complete"] = request
            return httpx.Response(200, json={"status": "ok"})
        if url.endswith("/fail"):
            seen["fail"] = json.loads(request.content)
            return httpx.Response(200, json={"status": "failed"})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.fixture
async def clip(tmp_path: Path) -> bytes:
    return await _make_clip(tmp_path / "src.mp4")


async def test_run_once_completes_with_signed_body(tmp_path: Path, clip: bytes) -> None:
    seen: dict[str, Any] = {}
    http = httpx.AsyncClient(transport=_transport(SEGMENT_ARGS, clip, seen))
    client = AgentClient("https://painel.test", TOKEN, KEY, http=http)
    outcome = await AgentRunner(client, tmp_path).run_once()
    assert outcome.status == "ok"

    request = seen["complete"]
    body = json.loads(request.content)
    assert body["frame_count"] == 30
    assert body["sha256"] == hashlib.sha256(seen["uploaded"]).hexdigest()
    assert body["size_bytes"] == len(seen["uploaded"])
    assert verify(
        KEY,
        ts=int(request.headers[TIMESTAMP_HEADER]),
        job_id=JOB,
        body=request.content,
        signature=request.headers[SIGNATURE_HEADER],
        now=int(request.headers[TIMESTAMP_HEADER]),
    )


async def test_refused_argument_never_runs_ffmpeg(tmp_path: Path, clip: bytes) -> None:
    seen: dict[str, Any] = {}
    evil = ["-y", "-i", "http://evil/x", "{output}"]
    http = httpx.AsyncClient(transport=_transport(evil, clip, seen))
    client = AgentClient("https://painel.test", TOKEN, KEY, http=http)
    outcome = await AgentRunner(client, tmp_path).run_once()
    assert outcome.code == "agent.args_refused"
    assert "complete" not in seen
    assert seen["fail"]["code"] == "agent.args_refused"
    assert seen["fail"]["retryable"] is False


async def test_empty_queue_is_idle(tmp_path: Path) -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(204)))
    client = AgentClient("https://painel.test", TOKEN, KEY, http=http)
    assert (await AgentRunner(client, tmp_path).run_once()).status == "idle"

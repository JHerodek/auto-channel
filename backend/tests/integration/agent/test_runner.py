"""Runner do agente (F6-T01b, passo 5): FFmpeg real curto e servidor falso (MockTransport)."""

import hashlib
import hmac
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx

from autochannel.agent.client import AgentClient
from autochannel.agent.runner import AgentRunner
from autochannel.agent.signing import SIGNATURE_HEADER, TIMESTAMP_HEADER, sign
from autochannel.render.ffmpeg.segment import build_segment_args
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec
from tests.integration.agent.support import render_video

KEY = b"k" * 32  # chave de teste inventada
JOB = "7d1f0c2e-9a4b-4c3d-8e2f-1a2b3c4d5e6f"
OUT_URL = "https://s3.test/out"
OUT_KEY = f"render/p/{JOB}/output.mp4"
ASS = (
    "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\n\n"
    "[V4+ Styles]\n"
    "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
    "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, "
    "BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
    "Style: Default,Inter,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,"
    "0,0,1,2,0,2,10,10,10,1\n\n"
    "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    "Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,Legenda de teste\n"
)


def segment_args(*, frames: int, caption: bool) -> list[str]:
    """Os mesmos argumentos que `remote_args` produz, com a cena de teste."""
    spec = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=Path("{input0}"),
        in_s=0.0,
        motion="fit",
        frame_count=frames,
        fps=30,
        clip_duration_s=2.0,
        overlays=(),
    )
    profile = replace(RenderProfile(width=1280, height=720, fps=30), encoder="libx264")
    return build_segment_args(
        spec,
        profile,
        "{output}",
        ass="{input1}" if caption else None,
        fonts_dir="{fonts}" if caption else None,
    )


class FakeServer:
    """Servidor falso: entrega um lease, serve os insumos e registra o que o agente devolve."""

    def __init__(
        self,
        lease: dict[str, Any] | None,
        *,
        clip: bytes = b"",
        ass: bytes | None = None,
        cancel: bool = False,
    ) -> None:
        self.lease = lease
        self.cancel = cancel
        self.assets: dict[str, bytes] = {"https://s3.test/input0": clip}
        if ass is not None:
            self.assets["https://s3.test/input1"] = ass
        self.gets: list[str] = []
        self.uploads: dict[str, bytes] = {}
        self.completes: list[dict[str, Any]] = []
        self.fails: list[dict[str, Any]] = []
        self.signatures_ok = 0
        self.signatures_bad = 0

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path.endswith("/lease"):
            if self.lease is None:
                return httpx.Response(204)
            lease, self.lease = self.lease, None
            return httpx.Response(200, json=lease)
        if request.method == "POST" and path.endswith("/heartbeat"):
            return httpx.Response(200, json={"cancel": self.cancel})
        if request.method == "POST" and (path.endswith("/complete") or path.endswith("/fail")):
            return self._signed(request, path)
        if request.method == "GET":
            self.gets.append(str(request.url))
            return httpx.Response(200, content=self.assets[str(request.url)])
        if request.method == "PUT":
            self.uploads[str(request.url)] = request.content
            return httpx.Response(200)
        return httpx.Response(404)

    def _signed(self, request: httpx.Request, path: str) -> httpx.Response:
        job_id = path.split("/")[-2]
        ts = int(request.headers[TIMESTAMP_HEADER])
        expected = sign(KEY, ts=ts, job_id=job_id, body=request.content)
        if not hmac.compare_digest(expected, request.headers[SIGNATURE_HEADER]):
            self.signatures_bad += 1
            return httpx.Response(401, json={"code": "agent.bad_signature"})
        self.signatures_ok += 1
        body = json.loads(request.content)
        if path.endswith("/complete"):
            self.completes.append(body)
            return httpx.Response(200, json={"status": "completed"})
        self.fails.append(body)
        return httpx.Response(200, json={"status": "queued"})


def _lease(
    args: list[str],
    inputs: list[dict[str, str]],
    *,
    frames: int,
    heartbeat_every_s: int = 15,
) -> dict[str, Any]:
    return {
        "job_id": JOB,
        "type": "render.segment",
        "heartbeat_every_s": heartbeat_every_s,
        "args": args,
        "inputs": inputs,
        "output": {"url": OUT_URL, "key": OUT_KEY},
        "expect": {"frame_count": frames, "segment_hash": "f" * 64},
    }


def _runner(server: FakeServer, tmp_path: Path) -> AgentRunner:
    http = httpx.AsyncClient(transport=httpx.MockTransport(server.handle))
    client = AgentClient("http://agent.test", token="acag_teste", signing_key=KEY, http=http)  # noqa: S106
    return AgentRunner(client, work_root=tmp_path / "work")


async def _clip(tmp_path: Path, frames: int) -> bytes:
    path = tmp_path / "clip-src.mp4"
    await render_video(path, frames)
    return path.read_bytes()


async def test_renders_with_caption_and_completes_with_a_valid_signature(tmp_path: Path) -> None:
    clip = await _clip(tmp_path, 60)
    lease = _lease(
        segment_args(frames=30, caption=True),
        [
            {"name": "input0", "url": "https://s3.test/input0"},
            {"name": "input1", "url": "https://s3.test/input1"},
        ],
        frames=30,
    )
    server = FakeServer(lease, clip=clip, ass=ASS.encode("utf-8"))
    assert await _runner(server, tmp_path).run_once() is True

    assert server.fails == []
    assert server.signatures_bad == 0
    assert server.signatures_ok == 1
    assert len(server.completes) == 1
    done = server.completes[0]
    uploaded = server.uploads[OUT_URL]
    assert done["frame_count"] == 30
    assert done["sha256"] == hashlib.sha256(uploaded).hexdigest()
    assert done["size_bytes"] == len(uploaded)
    assert done["output_key"] == OUT_KEY
    assert done["segment_hash"] == "f" * 64


async def test_arguments_outside_the_allowed_set_are_refused_before_any_download(
    tmp_path: Path,
) -> None:
    lease = _lease(["-i", "http://evil/x", "-frames:v", "1", "{output}"], [], frames=1)
    server = FakeServer(lease)
    assert await _runner(server, tmp_path).run_once() is True

    assert server.gets == []
    assert server.uploads == {}
    assert server.completes == []
    assert [item["code"] for item in server.fails] == ["agent.args_rejected"]
    assert server.fails[0]["retryable"] is False


async def test_ffmpeg_failure_is_reported_as_retryable(tmp_path: Path) -> None:
    clip = await _clip(tmp_path, 60)
    args = [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        "{input0}",
        "-pix_fmt",
        "formato_que_nao_existe",
        "-frames:v",
        "30",
        "{output}",
    ]
    lease = _lease(args, [{"name": "input0", "url": "https://s3.test/input0"}], frames=30)
    server = FakeServer(lease, clip=clip)
    assert await _runner(server, tmp_path).run_once() is True

    assert server.completes == []
    assert [item["code"] for item in server.fails] == ["ffmpeg_error"]
    assert server.fails[0]["retryable"] is True


async def test_frame_count_mismatch_is_a_permanent_failure(tmp_path: Path) -> None:
    clip = await _clip(tmp_path, 60)
    lease = _lease(
        segment_args(frames=30, caption=False),
        [{"name": "input0", "url": "https://s3.test/input0"}],
        frames=10,  # o servidor espera 10 quadros, o FFmpeg entrega 30
    )
    server = FakeServer(lease, clip=clip)
    assert await _runner(server, tmp_path).run_once() is True

    assert server.completes == []
    assert [item["code"] for item in server.fails] == ["render.frame_mismatch"]
    assert server.fails[0]["retryable"] is False


async def test_server_cancel_stops_ffmpeg_and_reports_the_lost_job(tmp_path: Path) -> None:
    clip = await _clip(tmp_path, 60)
    lease = _lease(
        segment_args(frames=900, caption=False),
        [{"name": "input0", "url": "https://s3.test/input0"}],
        frames=900,
        heartbeat_every_s=0,  # o primeiro batimento já chega e pede o cancelamento
    )
    server = FakeServer(lease, clip=clip, cancel=True)
    assert await _runner(server, tmp_path).run_once() is True

    assert server.completes == []
    assert [item["code"] for item in server.fails] == ["jobs.lease_lost"]
    assert server.fails[0]["retryable"] is False


async def test_no_work_returns_false_without_touching_the_disk(tmp_path: Path) -> None:
    server = FakeServer(None)
    assert await _runner(server, tmp_path).run_once() is False
    assert not (tmp_path / "work").exists()

"""Executa um lease do servidor: confere os argumentos, baixa os insumos, roda o FFmpeg e conclui.

O servidor é confiável, mas o agente roda no PC do usuário: nada é executado sem
`validate_ffmpeg_args`, que roda antes de qualquer download.
"""

import asyncio
import hashlib
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from autochannel.agent.client import AgentClient
from autochannel.render.ffmpeg.argcheck import (
    ArgumentRefusedError,
    fill_placeholders,
    validate_ffmpeg_args,
)
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import count_frames

FFMPEG_TIMEOUT_S = 600.0
LOCAL_NAMES: dict[str, str] = {"input0": "input0.bin", "input1": "input1.ass"}


@dataclass(frozen=True)
class RunOutcome:
    status: str  # "ok" | "error" | "idle"
    code: str = ""


class AgentRunner:
    def __init__(self, client: AgentClient, fonts_dir: Path) -> None:
        self._client = client
        self._fonts = fonts_dir

    async def run_once(self) -> RunOutcome:
        response = await self._client.lease({"capabilities": ["ffmpeg"], "slots_free": 1})
        if response.status_code == 204:
            return RunOutcome("idle")
        response.raise_for_status()
        lease: dict[str, Any] = response.json()
        job_id: str = lease["job_id"]
        with tempfile.TemporaryDirectory(prefix="agent-") as tmp:
            try:
                return await self._execute(job_id, lease, Path(tmp))
            except ArgumentRefusedError as exc:
                await self._client.fail(job_id, "agent.args_refused", str(exc), retryable=False)
                return RunOutcome("error", "agent.args_refused")
            except Exception as exc:
                await self._client.fail(
                    job_id, "agent.run_error", type(exc).__name__, retryable=True
                )
                return RunOutcome("error", "agent.run_error")

    async def _execute(self, job_id: str, lease: dict[str, Any], work: Path) -> RunOutcome:
        names = [item["name"] for item in lease["inputs"]]
        validate_ffmpeg_args(lease["args"], names)  # antes de baixar ou executar nada

        inputs: dict[str, Path] = {}
        for item in lease["inputs"]:
            dest = work / LOCAL_NAMES[item["name"]]
            await self._client.get_input(item["url"], dest)
            inputs[item["name"]] = dest

        output = work / "output.mp4"
        paths: dict[str, Path] = {**inputs, "output": output, "fonts": self._fonts}
        await run_checked(fill_placeholders(lease["args"], paths), timeout_s=FFMPEG_TIMEOUT_S)

        frames = await count_frames(output)
        if frames != lease["expect"]["frame_count"]:
            await self._client.fail(
                job_id, "render.frame_mismatch", f"{frames} quadros", retryable=True
            )
            return RunOutcome("error", "render.frame_mismatch")

        await self._client.put_output(lease["output"]["url"], output)
        size = (await asyncio.to_thread(output.stat)).st_size
        sha = await asyncio.to_thread(_sha256, output)
        response = await self._client.complete(
            job_id,
            {
                "segment_hash": lease["expect"]["segment_hash"],
                "frame_count": frames,
                "sha256": sha,
                "size_bytes": size,
                "output_key": lease["output"]["key"],
            },
        )
        response.raise_for_status()
        return RunOutcome("ok")


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as reader:
        for chunk in iter(lambda: reader.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

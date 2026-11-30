"""Runner do agente de render (F6-T01b, passo 5): um job por vez, do lease ao `complete`.

Ordem: lease → validação dos argumentos (antes de qualquer download ou execução) → download dos
insumos → FFmpeg com heartbeat → conferência dos quadros → upload da saída → `complete`.
Qualquer falha vira `fail` com `retryable` conforme o tipo de erro.
"""

import asyncio
import hashlib
import shutil
import tempfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final
from urllib.parse import urlsplit

import httpx

from autochannel.agent.client import AgentClient, AgentHttpError
from autochannel.pipeline.render_segments import FONTS_DIR
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.argcheck import (
    ArgCheckError,
    fill_placeholders,
    validate_ffmpeg_args,
)
from autochannel.render.ffmpeg.binaries import ffmpeg_path
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.ffmpeg.segment import SEGMENT_TIMEOUT_S, count_frames

OUTPUT_NAME: Final = "output.mp4"
CAPABILITIES: Final = ["ffmpeg"]  # o agente nunca anuncia `io` (ARQUITETURA §4.5)


MAX_INPUT_BYTES = 200 * 1024 * 1024  # teto de insumo: 200 MB (igual ao limite do Lambda)


_LOOPBACK_HOSTS: Final = frozenset({"127.0.0.1", "localhost"})


def _require_safe_url(url: str, what: str) -> None:
    """Aceita só HTTPS, ou HTTP para loopback exato (testes). Compara o host, não o prefixo."""
    parts = urlsplit(url)
    if parts.scheme == "https" and parts.hostname:
        return
    if parts.scheme == "http" and parts.hostname in _LOOPBACK_HOSTS:
        return
    raise ArgCheckError(f"{what} com esquema ou host não permitido")


class AgentJobError(Exception):
    """Falha do job do agente, já com a decisão de retry."""

    def __init__(self, code: str, message: str, *, retryable: bool) -> None:
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class AgentRunner:
    def __init__(self, client: AgentClient, *, work_root: Path) -> None:
        self._client = client
        self._work_root = work_root

    async def run_once(self) -> bool:
        """Pede um job e o executa. Devolve False quando não havia trabalho."""
        lease = await self._client.lease(capabilities=CAPABILITIES, slots_free=1)
        if lease is None:
            return False
        self._work_root.mkdir(parents=True, exist_ok=True)
        work = Path(tempfile.mkdtemp(prefix="agent-", dir=self._work_root))
        try:
            await self._execute(lease, work)
        finally:
            shutil.rmtree(work, ignore_errors=True)
        return True

    async def _execute(self, lease: Mapping[str, Any], work: Path) -> None:
        job_id = str(lease["job_id"])
        try:
            await self._render_and_complete(lease, work)
        except ArgCheckError as error:
            # Argumento recusado antes de qualquer download ou execução: não adianta tentar de novo.
            await self._fail(job_id, "agent.args_rejected", str(error), retryable=False)
        except AgentJobError as error:
            await self._fail(job_id, error.code, str(error), retryable=error.retryable)
        except RenderError as error:
            await self._fail(job_id, "ffmpeg_error", str(error), retryable=True)
        except (httpx.HTTPError, AgentHttpError) as error:
            await self._fail(job_id, "agent.transfer_failed", str(error), retryable=True)

    async def _render_and_complete(self, lease: Mapping[str, Any], work: Path) -> None:
        job_id = str(lease["job_id"])
        args: list[str] = list(lease["args"])
        inputs: list[dict[str, str]] = list(lease["inputs"])
        expect: Mapping[str, Any] = lease["expect"]
        output: Mapping[str, str] = lease["output"]
        # Validação primeiro: `-i http://…` e similares recusados sem nenhum download.
        validate_ffmpeg_args(args, [item["name"] for item in inputs])

        paths: dict[str, Path] = {}
        for item in inputs:
            target = work / item["name"]
            await self._download(item["url"], target)
            paths[item["name"]] = target
        out = work / OUTPUT_NAME
        paths["output"] = out
        paths["fonts"] = FONTS_DIR
        argv = fill_placeholders(args, paths)

        await self._run_ffmpeg(job_id, int(lease["heartbeat_every_s"]), argv)

        frames = await count_frames(out)
        if frames != int(expect["frame_count"]):
            raise AgentJobError(
                "render.frame_mismatch",
                f"{frames} quadros, esperado {expect['frame_count']}",
                retryable=False,
            )
        data = out.read_bytes()
        _require_safe_url(str(output["url"]), "saída")
        response = await self._client.http.put(output["url"], content=data)
        if not response.is_success:
            raise AgentJobError(
                "agent.upload_failed",
                f"upload recusado: HTTP {response.status_code}",
                retryable=True,
            )
        await self._client.complete(
            job_id,
            {
                "segment_hash": str(expect["segment_hash"]),
                "frame_count": frames,
                "sha256": hashlib.sha256(data).hexdigest(),
                "size_bytes": len(data),
                "output_key": str(output["key"]),
            },
        )

    async def _download(self, url: str, target: Path) -> None:
        """Baixa um insumo com teto de tamanho. Só HTTPS, exceto loopback de teste."""
        _require_safe_url(url, "insumo")
        total = 0
        async with self._client.http.stream("GET", url) as response:
            response.raise_for_status()
            with target.open("wb") as handle:
                async for chunk in response.aiter_bytes():
                    total += len(chunk)
                    if total > MAX_INPUT_BYTES:
                        raise ArgCheckError("insumo acima do limite de tamanho")
                    handle.write(chunk)

    async def _run_ffmpeg(self, job_id: str, every_s: int, argv: list[str]) -> None:
        """FFmpeg com heartbeat. Cancelamento pelo servidor (ou lease perdido) mata o processo."""
        lost: list[str] = []
        render = asyncio.create_task(
            run_checked(argv, timeout_s=SEGMENT_TIMEOUT_S, binary=ffmpeg_path())
        )

        async def beat() -> None:
            while True:
                await asyncio.sleep(every_s)
                try:
                    if await self._client.heartbeat(job_id, progress=0.0):
                        lost.append("cancelado pelo servidor")
                        render.cancel()
                        return
                except AgentHttpError as error:
                    lost.append(f"lease perdido ({error.code})")
                    render.cancel()
                    return
                except httpx.HTTPError:
                    continue  # falha de rede no batimento: tenta de novo no próximo ciclo

        beat_task = asyncio.create_task(beat())
        try:
            await render
        except asyncio.CancelledError:
            if lost:
                raise AgentJobError("jobs.lease_lost", lost[0], retryable=False) from None
            raise
        finally:
            beat_task.cancel()

    async def _fail(self, job_id: str, code: str, message: str, *, retryable: bool) -> None:
        try:
            await self._client.fail(job_id, code=code, message=message, retryable=retryable)
        except AgentHttpError:
            # Lease já perdido ou job resolvido: o servidor é quem manda, não há o que fazer aqui.
            return

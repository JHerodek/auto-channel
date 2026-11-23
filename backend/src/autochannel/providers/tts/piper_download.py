"""Download de vozes Piper com verificação (F2-T15, passo 3).

Só baixa as URLs do catálogo (a URL que vem do cliente é ignorada). Confere o SHA-256 de cada
arquivo antes de instalar; qualquer divergência, estouro de tamanho ou cancelamento apaga os
temporários e nada fica instalado. Redirecionamentos só vão para hosts do Hugging Face, em HTTPS.
"""

import asyncio
import hashlib
import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

import httpx

from autochannel.config import data_paths, get_settings
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler
from autochannel.providers.tts.piper_catalog import PiperVoice, exhibited, find, load_catalog

VOICE_DOWNLOAD_JOB = "voice.download"
DOWNLOAD_RATE_KEY = "huggingface:download"
CHUNK = 1024 * 1024
TIMEOUT_S = 60.0
TOTAL_TIMEOUT_S = 1800.0
SIZE_SLACK = 1.1  # o arquivo pode passar até 10% do tamanho anunciado no catálogo
ALLOWED_HOST_SUFFIXES = ("huggingface.co", "hf.co")


def _host_allowed(host: str) -> bool:
    return any(host == suffix or host.endswith("." + suffix) for suffix in ALLOWED_HOST_SUFFIXES)


async def _refuse_foreign_hosts(request: httpx.Request) -> None:
    """Cada requisição (inclusive redirecionamentos) só vai para HTTPS em host do Hugging Face."""
    if request.url.scheme != "https" or not _host_allowed(request.url.host):
        raise PermanentError("voice.host_refused", "Endereço de download fora do permitido.")


async def _stream_to(client: httpx.AsyncClient, url: str, part: Path, max_bytes: int) -> str:
    digest = hashlib.sha256()
    handle = await asyncio.to_thread(part.open, "wb")
    written = 0
    try:
        async with client.stream("GET", url) as response:
            response.raise_for_status()
            announced = response.headers.get("content-length")
            if announced is not None and int(announced) > max_bytes:
                raise PermanentError("voice.too_large", "Arquivo maior que o anunciado.")
            async for chunk in response.aiter_bytes(CHUNK):
                written += len(chunk)
                if written > max_bytes:
                    raise PermanentError("voice.too_large", "Arquivo maior que o anunciado.")
                digest.update(chunk)
                await asyncio.to_thread(handle.write, chunk)
    finally:
        await asyncio.to_thread(handle.close)
    return digest.hexdigest()


async def download_voice(
    client: httpx.AsyncClient,
    voice: PiperVoice,
    voices_dir: Path,
    accepted_license: bool,
) -> Path:
    if accepted_license is not True:
        raise PermanentError("voice.license_not_accepted", "É preciso aceitar a licença da voz.")
    if voice.commercial_use_ok is not True:
        raise PermanentError("voice.not_in_catalog", "Voz fora da lista de uso comercial.")
    await asyncio.to_thread(voices_dir.mkdir, parents=True, exist_ok=True)
    needed_bytes = voice.size_mb * 1024 * 1024 * 2
    if shutil.disk_usage(voices_dir).free < needed_bytes:
        raise PermanentError("voice.disk_full", "Espaço insuficiente para a voz.")

    max_model = int(voice.size_mb * 1024 * 1024 * SIZE_SLACK)
    max_config = 1024 * 1024  # o config da voz é um JSON pequeno
    config_final = voices_dir / f"{voice.id}.onnx.json"
    model_final = voices_dir / f"{voice.id}.onnx"
    # Ordem: o config primeiro. A voz só conta como instalada quando o `.onnx` existe.
    pending = [
        (voice.config_url, voice.sha256_config, config_final, max_config),
        (voice.model_url, voice.sha256_model, model_final, max_model),
    ]
    parts: list[Path] = []
    try:
        for url, expected, final, limit in pending:
            fd, name = await asyncio.to_thread(
                tempfile.mkstemp, dir=voices_dir, prefix=f"{final.name}.", suffix=".part"
            )
            os.close(fd)
            part = Path(name)
            parts.append(part)
            digest = await _stream_to(client, url, part, limit)
            if digest != expected:
                raise PermanentError("voice.checksum_mismatch", "O arquivo baixado não confere.")
        for part, (_, _, final, _) in zip(parts, pending, strict=True):
            await asyncio.to_thread(os.replace, part, final)
    except BaseException:
        for part in parts:
            await asyncio.to_thread(part.unlink, missing_ok=True)
        raise
    return model_final


@job_handler(VOICE_DOWNLOAD_JOB)
async def download_voice_job(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    voice_id = str(payload.get("voice_id", ""))
    voice = find(exhibited(load_catalog()), voice_id)
    if voice is None:
        raise PermanentError("voice.not_in_catalog", "Voz desconhecida.")
    voices_dir = data_paths(get_settings()).db.parent / "voices"
    await ctx.progress(0.0, f"Baixando {voice.id}")
    async with asyncio.timeout(TOTAL_TIMEOUT_S):
        async with httpx.AsyncClient(
            timeout=TIMEOUT_S,
            follow_redirects=True,
            max_redirects=5,
            event_hooks={"request": [_refuse_foreign_hosts]},
        ) as client:
            installed = await download_voice(
                client, voice, voices_dir, accepted_license=payload.get("accepted_license") is True
            )
    await ctx.progress(1.0, "Voz instalada")
    return {"voice_id": voice.id, "file": installed.name}

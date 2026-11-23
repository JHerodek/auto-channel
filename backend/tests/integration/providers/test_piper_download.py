import hashlib
from pathlib import Path

import httpx
import pytest

from autochannel.jobs.errors import PermanentError
from autochannel.providers.tts.piper_catalog import PiperVoice
from autochannel.providers.tts.piper_download import download_voice

MODEL = b"modelo-onnx-de-teste"
CONFIG = b'{"sample_rate": 22050}'


def _voice(model_sha: str, config_sha: str) -> PiperVoice:
    return PiperVoice(
        id="pt_BR-teste-medium",
        language="pt-BR",
        model_url="https://huggingface.co/rhasspy/piper-voices/resolve/main/x.onnx",
        config_url="https://huggingface.co/rhasspy/piper-voices/resolve/main/x.onnx.json",
        sha256_model=model_sha,
        sha256_config=config_sha,
        size_mb=1,
        license_name="CC0",
        license_url="https://example.test/licenca",
        commercial_use_ok=True,
    )


def _client(model: bytes, config: bytes) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        body = model if request.url.path.endswith(".onnx") else config
        return httpx.Response(200, content=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _assert_installed(folder: Path, installed: Path) -> None:
    assert installed == folder / "pt_BR-teste-medium.onnx"
    assert installed.read_bytes() == MODEL
    assert (folder / "pt_BR-teste-medium.onnx.json").read_bytes() == CONFIG
    assert not list(folder.glob("*.part"))


def _assert_empty(folder: Path) -> None:
    assert list(folder.iterdir()) == []


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.mark.asyncio
async def test_matching_checksums_install_both_files(tmp_path: Path) -> None:
    voice = _voice(_sha(MODEL), _sha(CONFIG))
    async with _client(MODEL, CONFIG) as client:
        installed = await download_voice(client, voice, tmp_path, accepted_license=True)

    _assert_installed(tmp_path, installed)


@pytest.mark.asyncio
async def test_wrong_checksum_installs_nothing(tmp_path: Path) -> None:
    voice = _voice("0" * 64, _sha(CONFIG))
    async with _client(MODEL, CONFIG) as client:
        with pytest.raises(PermanentError) as caught:
            await download_voice(client, voice, tmp_path, accepted_license=True)

    assert caught.value.code == "voice.checksum_mismatch"
    _assert_empty(tmp_path)


@pytest.mark.asyncio
async def test_without_license_acceptance_nothing_is_downloaded(tmp_path: Path) -> None:
    voice = _voice(_sha(MODEL), _sha(CONFIG))
    async with _client(MODEL, CONFIG) as client:
        with pytest.raises(PermanentError) as caught:
            await download_voice(client, voice, tmp_path, accepted_license=False)

    assert caught.value.code == "voice.license_not_accepted"
    _assert_empty(tmp_path)


@pytest.mark.asyncio
async def test_oversized_file_is_refused_and_nothing_installed(tmp_path: Path) -> None:
    voice = _voice(_sha(MODEL), _sha(CONFIG))
    voice = PiperVoice(**{**voice.__dict__, "size_mb": 0})
    async with _client(MODEL * 10, CONFIG) as client:
        with pytest.raises(PermanentError) as caught:
            await download_voice(client, voice, tmp_path, accepted_license=True)

    assert caught.value.code == "voice.too_large"
    _assert_empty(tmp_path)


@pytest.mark.asyncio
async def test_request_to_foreign_host_is_refused() -> None:
    from autochannel.providers.tts.piper_download import _refuse_foreign_hosts

    with pytest.raises(PermanentError) as caught:
        await _refuse_foreign_hosts(httpx.Request("GET", "https://evil.test/a.onnx"))
    assert caught.value.code == "voice.host_refused"
    with pytest.raises(PermanentError):
        await _refuse_foreign_hosts(httpx.Request("GET", "http://huggingface.co/a.onnx"))
    # Subdomínio do Hugging Face em HTTPS passa.
    await _refuse_foreign_hosts(httpx.Request("GET", "https://cdn.hf.co/a.onnx"))

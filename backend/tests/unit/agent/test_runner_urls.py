"""Checagem de URL do runner do agente: compara o host, não o prefixo."""

import pytest

from autochannel.agent.runner import _require_safe_url
from autochannel.render.ffmpeg.argcheck import ArgCheckError


@pytest.mark.parametrize(
    "url",
    [
        "https://bucket.s3.amazonaws.com/x",
        "http://127.0.0.1:8000/x",
        "http://localhost/x",
    ],
)
def test_accepts_https_and_exact_loopback(url: str) -> None:
    _require_safe_url(url, "insumo")


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost.evil.example/x",
        "http://127.0.0.1.nip.io/x",
        "http://painel.example.com/x",
        "file:///etc/passwd",
        "ftp://example.com/x",
    ],
)
def test_rejects_prefix_tricks_and_other_schemes(url: str) -> None:
    with pytest.raises(ArgCheckError):
        _require_safe_url(url, "saída")

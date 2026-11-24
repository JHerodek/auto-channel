"""Teste de conexão do ComfyUI (F3-T26, passo 1): alcance, VRAM e workflow, com MockTransport."""

import httpx
import pytest

from autochannel.providers.video.comfyui import check_connection

GIB = 1024 * 1024 * 1024


def _stats(vram_total_gib: int) -> dict[str, object]:
    return {
        "system": {"comfyui_version": "0.3.10"},
        "devices": [
            {
                "name": "NVIDIA RTX",
                "vram_total": vram_total_gib * GIB,
                "vram_free": (vram_total_gib - 2) * GIB,
            }
        ],
    }


def _transport(status: int, body: dict[str, object] | None = None) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/system_stats"
        return httpx.Response(status, json=body or {})

    return httpx.MockTransport(handler)


async def test_normal_machine_reports_gpu_and_no_warnings() -> None:
    report = await check_connection(
        "http://127.0.0.1:8188", "wan22_5b_t2v@v1", transport=_transport(200, _stats(12))
    )

    assert report["reachable"] is True
    assert report["version"] == "0.3.10"
    assert report["devices"][0] == {
        "name": "NVIDIA RTX",
        "vram_total_mb": 12 * 1024,
        "vram_free_mb": 10 * 1024,
    }
    assert report["warnings"] == []
    assert report["workflow_ok"] is True


async def test_six_gigabytes_gives_a_low_vram_warning_not_a_failure() -> None:
    report = await check_connection(
        "http://127.0.0.1:8188", "wan22_5b_t2v@v1", transport=_transport(200, _stats(6))
    )

    assert report["reachable"] is True
    assert report["warnings"] == ["low_vram"]


async def test_refused_connection_is_reported_with_a_hint() -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("recusada", request=request)

    report = await check_connection(
        "http://127.0.0.1:8188", "wan22_5b_t2v@v1", transport=httpx.MockTransport(refuse)
    )

    assert report["reachable"] is False
    assert report["hint"] == "Abra o ComfyUI e confira a URL."


async def test_unknown_workflow_is_flagged() -> None:
    report = await check_connection(
        "http://127.0.0.1:8188", "nao_existe@v9", transport=_transport(200, _stats(12))
    )

    assert report["workflow_ok"] is False
    assert "não existe" in str(report["hint"])


@pytest.mark.parametrize("url", ["http://169.254.169.254", "http://evil.example"])
async def test_remote_hosts_are_refused_before_any_request(url: str) -> None:
    from autochannel.domain.errors import DomainError

    with pytest.raises(DomainError) as error:
        await check_connection(url, "wan22_5b_t2v@v1", transport=_transport(200, _stats(12)))
    assert error.value.code == "comfy.url_not_allowed"

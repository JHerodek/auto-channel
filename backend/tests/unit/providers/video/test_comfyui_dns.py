"""`allow_remote` do ComfyUI: host resolvido e checado (resolvedor injetado, sem rede)."""

import httpx
import pytest

from autochannel.domain.errors import DomainError
from autochannel.providers.llm.errors import ProviderUnavailableError
from autochannel.providers.video.comfyui import (
    ComfyUIProvider,
    check_connection,
    ensure_host_safe,
)
from autochannel.providers.video.port import VideoGenHandle

OK_TRANSPORT = httpx.MockTransport(lambda request: httpx.Response(200, json={"devices": []}))


def _resolver(*addresses: str):  # type: ignore[no-untyped-def]
    async def resolve(host: str) -> list[str]:
        return list(addresses)

    return resolve


@pytest.mark.parametrize(
    "addresses",
    [
        ["169.254.169.254"],
        ["93.184.216.34", "169.254.169.254"],  # basta UM IP ruim
        ["fd00:ec2::254"],
        ["fe80::1%eth0"],
        ["0.0.0.0"],  # noqa: S104 - endereço a ser recusado
        ["::ffff:169.254.169.254"],
    ],
)
async def test_hostname_resolving_to_a_blocked_address_is_refused(addresses: list[str]) -> None:
    with pytest.raises(DomainError) as error:
        await ensure_host_safe("http://comfy.example:8188", _resolver(*addresses))
    assert error.value.code == "comfy.url_not_allowed"


async def test_hostname_resolving_to_public_address_is_accepted() -> None:
    await ensure_host_safe("http://comfy.example:8188", _resolver("93.184.216.34"))


async def test_dns_failure_is_a_network_error() -> None:
    async def failing(host: str) -> list[str]:
        raise OSError("nxdomain")

    with pytest.raises(httpx.ConnectError):
        await ensure_host_safe("http://comfy.example", failing)


async def test_check_connection_refuses_name_pointing_to_metadata() -> None:
    with pytest.raises(DomainError):
        await check_connection(
            "http://comfy.example",
            "wan22_5b_t2v@v1",
            allow_remote=True,
            transport=OK_TRANSPORT,
            resolver=_resolver("169.254.169.254"),
        )


async def test_provider_revalidates_on_every_request_against_rebinding() -> None:
    answers = [["93.184.216.34"], ["169.254.169.254"]]  # 1ª resolução ok, 2ª virou metadados

    async def rebinding(host: str) -> list[str]:
        return answers.pop(0)

    provider = ComfyUIProvider(
        "http://comfy.example",
        "wan22_5b_t2v@v1",
        allow_remote=True,
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json={})),
        resolver=rebinding,
    )
    handle = VideoGenHandle(provider="comfyui", operation_id="x")

    await provider.poll(handle)
    with pytest.raises(DomainError):
        await provider.poll(handle)


async def test_provider_dns_failure_is_provider_unavailable_or_connect_error() -> None:
    async def failing(host: str) -> list[str]:
        raise OSError("nxdomain")

    provider = ComfyUIProvider(
        "http://comfy.example",
        "wan22_5b_t2v@v1",
        allow_remote=True,
        transport=OK_TRANSPORT,
        resolver=failing,
    )
    with pytest.raises((httpx.ConnectError, ProviderUnavailableError)):
        await provider.poll(VideoGenHandle(provider="comfyui", operation_id="x"))

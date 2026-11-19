"""Encode de teste de um encoder do FFmpeg (F2-T03).

O FFmpeg lista NVENC, QSV e AMF compilados mesmo sem a GPU, e o encoder falha só ao abrir. Estar
na lista de `ffmpeg -encoders` não significa estar utilizável: só um encode de teste prova.
"""

from collections.abc import Awaitable, Callable

import structlog

from autochannel.domain.errors import DomainError
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.run import Completed, run_checked

Runner = Callable[..., Awaitable[Completed]]

# 1 quadro de fonte sintética, saída descartada (256x256 atende o mínimo do NVENC).
TEST_ENCODE_TIMEOUT_S = 10


def test_encode_args(encoder: str) -> list[str]:
    return [
        "-hide_banner",
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=256x256:r=30:d=0.1",
        "-frames:v",
        "1",
        "-c:v",
        encoder,
        "-f",
        "null",
        "-",
    ]


async def probe_encoder(encoder: str, *, runner: Runner = run_checked) -> bool:
    """`True` se o encoder codifica 1 quadro nesta máquina; falha ou timeout é `False`."""
    try:
        await runner(test_encode_args(encoder), timeout_s=TEST_ENCODE_TIMEOUT_S)
    except (RenderError, DomainError) as error:
        structlog.get_logger().warning(
            "render.hardware_encoder_unusable", encoder=encoder, error=str(error)[:300]
        )
        return False
    return True

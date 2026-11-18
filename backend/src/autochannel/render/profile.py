"""Perfil de render e normalização rígida dos segmentos (ADR-004). Função pura, exceto a consulta
de encoders disponíveis, que roda o FFmpeg fixado."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass

import structlog

from autochannel.domain.errors import DomainError
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_path, ffmpeg_version
from autochannel.render.ffmpeg.run import Completed, run_checked
from autochannel.settings.schemas import RenderSettings, VideoSettings

RESOLUTIONS: dict[str, tuple[int, int]] = {"720p": (1280, 720), "1080p": (1920, 1080)}

# Parâmetros de cada encoder, sem o GOP (que vem do perfil). Só libx264 foi testado neste
# ambiente; os de hardware são de referência e precisam de validação com GPU real.
HARDWARE_ENCODERS = frozenset({"h264_nvenc", "h264_qsv", "h264_amf"})
SUPPORTED_ENCODERS = frozenset({"libx264"}) | HARDWARE_ENCODERS


@dataclass(frozen=True)
class RenderProfile:
    width: int = 1280
    height: int = 720
    fps: int = 30
    encoder: str = "libx264"
    preset: str = "veryfast"
    crf: int = 23
    gop: int = 60  # 2 s em 30 fps; keyframe no primeiro quadro
    pix_fmt: str = "yuv420p"
    h264_profile: str = "high"
    h264_level: str = "4.1"
    timescale: int = 90000

    def normalization_args(self) -> list[str]:
        """Argumentos de codificação de um segmento de vídeo. Sem áudio (`-an`)."""
        args = [
            "-c:v",
            self.encoder,
            "-pix_fmt",
            self.pix_fmt,
            "-profile:v",
            self.h264_profile,
            "-level",
            self.h264_level,
            "-r",
            str(self.fps),
            "-fps_mode",
            "cfr",
            "-video_track_timescale",
            str(self.timescale),
        ]
        args += self._encoder_args()
        args.append("-an")
        return args

    def _encoder_args(self) -> list[str]:
        gop = str(self.gop)
        crf = str(self.crf)
        if self.encoder == "libx264":
            return [
                "-preset",
                self.preset,
                "-crf",
                crf,
                "-x264-params",
                f"keyint={gop}:min-keyint={gop}:scenecut=0:open-gop=0",
            ]
        if self.encoder == "h264_nvenc":  # não testado: sem GPU NVIDIA neste ambiente
            return ["-preset", "p4", "-rc", "constqp", "-qp", crf, "-g", gop]
        if self.encoder == "h264_qsv":  # não testado: sem Intel QSV neste ambiente
            return ["-preset", "veryfast", "-global_quality", crf, "-g", gop]
        if self.encoder == "h264_amf":  # não testado: sem AMD neste ambiente
            return ["-quality", "speed", "-rc", "cqp", "-qp_i", crf, "-qp_p", crf, "-g", gop]
        raise ValueError(f"encoder sem parâmetros: {self.encoder}")

    def hash(self) -> str:
        """Identidade do perfil para cache: os campos e a versão do FFmpeg fixado."""
        payload = json.dumps(
            {"profile": asdict(self), "ffmpeg": ffmpeg_version()},
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def resolve_encoder(requested: str, available: frozenset[str]) -> str:
    """Encoder pedido se o FFmpeg o tem; senão libx264, com aviso no log."""
    if requested in SUPPORTED_ENCODERS and requested in available:
        return requested
    if requested != "libx264":
        structlog.get_logger().warning(
            "render.encoder_fallback", requested=requested, used="libx264"
        )
    return "libx264"


DEFAULT_ENCODERS: frozenset[str] = frozenset({"libx264"})

# Encoders por binário do FFmpeg, detectados uma vez por processo. A chave é o caminho do binário:
# trocar o FFmpeg (ex.: `FFMPEG_PATH` nos testes) não serve a lista do anterior.
_ENCODERS_BY_BINARY: dict[str, frozenset[str]] = {}


def parse_encoders(output: str) -> frozenset[str]:
    """Nomes dos encoders de vídeo na saída de `ffmpeg -encoders` (linhas `V....D nome ...`)."""
    names: set[str] = set()
    for line in output.splitlines():
        parts = line.split()
        # A legenda do cabeçalho (`V..... = Video`) tem a mesma forma de uma linha de encoder.
        if len(parts) >= 2 and parts[0].startswith("V") and parts[1] != "=":
            names.add(parts[1])
    return frozenset(names)


Runner = Callable[..., Awaitable[Completed]]

# Encode de teste: 1 quadro de fonte sintética, saída descartada (256x256 atende o mínimo do NVENC).
TEST_ENCODE_TIMEOUT_S = 10


def _test_encode_args(encoder: str) -> list[str]:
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


async def verify_hardware_encoders(
    listed: frozenset[str], *, runner: Runner = run_checked
) -> frozenset[str]:
    """Tira de `listed` os encoders de hardware que não conseguem codificar 1 quadro.

    O FFmpeg lista NVENC/QSV/AMF compilados mesmo sem a GPU; só o encode de teste prova que a
    máquina os usa. Falha ou timeout: o encoder sai da lista (e o render cai em `libx264`).
    """
    usable = set(listed - HARDWARE_ENCODERS)
    for encoder in sorted(listed & HARDWARE_ENCODERS):
        try:
            await runner(_test_encode_args(encoder), timeout_s=TEST_ENCODE_TIMEOUT_S)
        except (RenderError, DomainError) as error:
            structlog.get_logger().warning(
                "render.hardware_encoder_unusable", encoder=encoder, error=str(error)[:300]
            )
        else:
            usable.add(encoder)
    return frozenset(usable)


async def _probe_encoders() -> frozenset[str]:
    # `run_checked` usa subprocess assíncrono (lista de argumentos, sem shell, com timeout):
    # não bloqueia o loop, então não precisa de thread.
    done = await run_checked(["-hide_banner", "-encoders"], timeout_s=30)
    listed = parse_encoders(done.stdout.decode("utf-8", "replace"))
    return await verify_hardware_encoders(listed)


async def available_encoders() -> frozenset[str]:
    """Encoders que o FFmpeg fixado oferece (`ffmpeg -encoders`), consultado uma vez por binário.

    Se a consulta falhar, devolve só `libx264` **sem guardar** o resultado: a próxima chamada tenta
    de novo. Encoders de hardware só entram se um encode de teste de 1 quadro
    funcionar (o FFmpeg os lista mesmo sem a GPU).
    """
    try:
        key = str(ffmpeg_path())
        cached = _ENCODERS_BY_BINARY.get(key)
        if cached is not None:
            return cached
        found = await _probe_encoders()
    except (RenderError, DomainError) as error:
        structlog.get_logger().warning("render.encoder_probe_failed", error=str(error))
        return DEFAULT_ENCODERS
    _ENCODERS_BY_BINARY[key] = found
    return found


def clear_encoder_cache() -> None:
    _ENCODERS_BY_BINARY.clear()


def profile_from_settings(
    render: RenderSettings,
    video: VideoSettings,
    *,
    available: frozenset[str] = DEFAULT_ENCODERS,
) -> RenderProfile:
    width, height = RESOLUTIONS[video.resolution]
    return RenderProfile(
        width=width,
        height=height,
        fps=video.fps,
        encoder=resolve_encoder(render.encoder, available),
        preset=render.preset,
        crf=render.crf,
        gop=video.fps * 2,
    )


async def build_profile(render: RenderSettings, video: VideoSettings) -> RenderProfile:
    """Perfil de render da máquina: o único ponto que o pipeline usa, para que a timeline e os
    segmentos calculem o mesmo hash (encoder detectado, com fallback para libx264)."""
    return profile_from_settings(render, video, available=await available_encoders())

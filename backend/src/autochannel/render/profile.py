"""Perfil de render e normalização rígida dos segmentos (ADR-004). Função pura, exceto a consulta
de encoders disponíveis, que roda o FFmpeg fixado."""

import hashlib
import json
from dataclasses import asdict, dataclass

import structlog

from autochannel.render.ffmpeg.binaries import ffmpeg_version
from autochannel.render.ffmpeg.run import run_checked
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


async def available_encoders() -> frozenset[str]:
    """Encoders que o FFmpeg fixado oferece (`ffmpeg -encoders`)."""
    done = await run_checked(["-hide_banner", "-encoders"], timeout_s=30)
    names: set[str] = set()
    for line in done.stdout.decode("utf-8", "replace").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("V"):
            names.add(parts[1])
    return frozenset(names)


def profile_from_settings(
    render: RenderSettings,
    video: VideoSettings,
    *,
    available: frozenset[str] = frozenset({"libx264"}),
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

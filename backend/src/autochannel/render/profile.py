"""Perfil de render e normalização rígida dos segmentos (ADR-004). Função pura, exceto a consulta
de encoders disponíveis, que roda o FFmpeg fixado."""

import hashlib
import json
from dataclasses import asdict, dataclass

import structlog

from autochannel.domain.errors import DomainError
from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_path, ffmpeg_version
from autochannel.render.ffmpeg.encoders import Runner, probe_encoder
from autochannel.render.ffmpeg.run import run_checked
from autochannel.settings.schemas import RenderSettings, VideoSettings

RESOLUTIONS: dict[str, tuple[int, int]] = {"720p": (1280, 720), "1080p": (1920, 1080)}

# Parâmetros de cada encoder, sem o GOP (que vem do perfil). Só libx264 foi testado neste
# ambiente; os de hardware são de referência e precisam de validação com GPU real.
HARDWARE_ENCODERS = frozenset({"h264_nvenc", "h264_qsv", "h264_amf"})
SUPPORTED_ENCODERS = frozenset({"libx264"}) | HARDWARE_ENCODERS

# Versão da receita de cor (matriz, faixa e tags de todo segmento e junção). Entra no hash do
# perfil: mudou o filtro de cor, sobe aqui e o cache antigo é refeito uma vez.
# 1 = conversão explícita para BT.709/faixa limitada (tv) com tags gravadas no encode.
COLOR_RECIPE_VERSION = 1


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
    # Cor de saída de todo segmento (ADR-004): BT.709 com faixa limitada, seja qual for a fonte.
    color_space: str = "bt709"
    color_primaries: str = "bt709"
    color_trc: str = "bt709"
    color_range: str = "tv"

    def color_filters(self) -> str:
        """Fim de todo grafo de segmento/junção: converte matriz e faixa e grava as tags.

        O `scale` lê a matriz e a faixa de cada quadro (sem tag, assume BT.601, como o FFmpeg) e
        converte para BT.709/tv; o `setparams` grava primárias e transferência. As primárias não
        são convertidas (só marcadas): BT.601 e BT.709 têm gamute quase igual e a conversão de
        gamute do swscale passa por RGBA de 16 bits, cara demais para hardware limitado.
        Sem isso, uma fonte com outras tags deixaria o segmento diferente dos vizinhos e o
        filtergraph seria reiniciado na troca de segmento.
        """
        return (
            f"scale=out_color_matrix={self.color_space}:out_range={self.color_range},"
            f"format={self.pix_fmt},"
            f"setparams=colorspace={self.color_space}:color_primaries={self.color_primaries}:"
            f"color_trc={self.color_trc}:range={self.color_range}"
        )

    def normalization_args(self) -> list[str]:
        """Argumentos de codificação de um segmento de vídeo. Sem áudio (`-an`)."""
        args = [
            "-c:v",
            self.encoder,
            "-pix_fmt",
            self.pix_fmt,
            "-colorspace",
            self.color_space,
            "-color_primaries",
            self.color_primaries,
            "-color_trc",
            self.color_trc,
            "-color_range",
            self.color_range,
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
        """Identidade do perfil para cache: os campos, a receita de cor e o FFmpeg fixado."""
        payload = json.dumps(
            {
                "profile": asdict(self),
                "color_recipe": COLOR_RECIPE_VERSION,
                "ffmpeg": ffmpeg_version(),
            },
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


async def verify_hardware_encoders(
    listed: frozenset[str], *, runner: Runner = run_checked
) -> frozenset[str]:
    """Tira de `listed` os encoders de hardware que não conseguem codificar 1 quadro.

    O FFmpeg lista NVENC/QSV/AMF compilados mesmo sem a GPU; só o encode de teste prova que a
    máquina os usa. Falha ou timeout: o encoder sai da lista (e o render cai em `libx264`).
    """
    usable = set(listed - HARDWARE_ENCODERS)
    for encoder in sorted(listed & HARDWARE_ENCODERS):
        if await probe_encoder(encoder, runner=runner):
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


VARIANT_SIZES: dict[str, tuple[int, int]] = {
    "long_16x9": (1280, 720),
    "short_9x16": (720, 1280),
}


def variant_size(variant: str) -> tuple[int, int]:
    """Largura e altura de cada variante do render (F3-T01). Hash do perfil muda com o tamanho."""
    try:
        return VARIANT_SIZES[variant]
    except KeyError as error:
        raise ValueError(f"variante desconhecida: {variant}") from error

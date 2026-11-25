"""Montagem do vídeo final (ARQUITETURA §4.4 item 7, F1-T19).

Os segmentos já têm o mesmo perfil, então entram com `concat -c copy` (sem recodificar o vídeo).
O áudio mestre entra como segunda entrada. Sem `-shortest`: a checagem de duração confere se os
dois fluxos batem (±1 quadro) e, se não baterem, apaga a saída em vez de entregar um desvio.
"""

import asyncio
import json
from pathlib import Path

from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_path, ffprobe_path
from autochannel.render.ffmpeg.run import run_checked
from autochannel.render.timeline import VideoCut

ASSEMBLE_TIMEOUT_S = 1800
PROBE_TIMEOUT_S = 60
_QUIET = ["-y", "-hide_banner", "-loglevel", "error"]


def concat_list_text(segments: list[Path]) -> str:
    """Lista do demuxer `concat`, uma linha por segmento na ordem da timeline.

    Caminhos absolutos; a aspa simples é escapada como `'\\''`, que é a sintaxe do próprio FFmpeg.
    """
    lines = []
    for segment in segments:
        escaped = str(segment.resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    return "\n".join(lines) + "\n"


def build_assemble_command(list_path: str, audio_path: str, output: str) -> list[str]:
    return [
        *_QUIET,
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        list_path,
        "-i",
        audio_path,
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        output,
    ]


def build_video_cut_command(joined: str, output: str, video_cut: VideoCut) -> list[str]:
    """Corte exato de quadros do vídeo montado (trecho alargado por transição, F3-T21).

    `-reinit_filter 0`: segmentos com metadados de cor diferentes (a tag da fonte que sobra no
    segmento) fariam o FFmpeg reiniciar o filtergraph no meio do vídeo montado, e o `trim`, que
    conta quadros, recomeçaria do zero a cada segmento: o trecho saía com menos quadros que o
    áudio (`render.av_drift`). Resolução, fps e `pix_fmt` são os mesmos em todo segmento.
    """
    first, count = video_cut.offset_frames, video_cut.frames
    return [
        *_QUIET,
        "-reinit_filter",
        "0",
        "-i",
        joined,
        "-vf",
        f"trim=start_frame={first}:end_frame={first + count},setpts=PTS-STARTPTS",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        *video_cut.encode_args,
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        output,
    ]


async def _stream_durations(path: Path) -> dict[str, float]:
    done = await run_checked(
        [
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,duration",
            "-of",
            "json",
            str(path),
        ],
        timeout_s=PROBE_TIMEOUT_S,
        binary=ffprobe_path(),
    )
    durations: dict[str, float] = {}
    for stream in json.loads(done.stdout.decode("utf-8")).get("streams") or []:
        kind = stream.get("codec_type")
        raw = stream.get("duration")
        if kind in {"video", "audio"} and raw not in (None, "N/A"):
            durations[kind] = float(raw)
    return durations


async def check_av_duration(path: Path, fps: int) -> None:
    """Confere que vídeo e áudio duram o mesmo, com até 1 quadro de tolerância.

    Se não baterem, apaga o arquivo e levanta `render.av_drift`.
    """
    durations = await _stream_durations(path)
    if "video" not in durations or "audio" not in durations:
        await asyncio.to_thread(path.unlink, True)
        raise RenderError("a saída não tem vídeo e áudio", code="render.av_drift")
    drift = abs(durations["video"] - durations["audio"])
    if drift > 1 / fps:
        await asyncio.to_thread(path.unlink, True)
        raise RenderError(
            f"vídeo e áudio diferem em {drift:.3f} s (limite {1 / fps:.3f} s)",
            code="render.av_drift",
        )


async def assemble(
    segments: list[Path],
    audio: Path,
    output: Path,
    work_dir: Path,
    *,
    fps: int,
    video_cut: VideoCut | None = None,
) -> None:
    """Monta `segments` + `audio` em `output` e confere a duração antes de devolver.

    `video_cut` = (quadro inicial, quadros) corta o vídeo montado com precisão de quadro (trecho
    alargado por transição). Só esse caso recodifica o vídeo; o normal segue em `-c copy`.
    """
    list_path = work_dir / "concat_list.txt"
    text = concat_list_text(segments)
    await asyncio.to_thread(list_path.write_text, text, "utf-8")
    if video_cut is None:
        args = build_assemble_command(str(list_path), str(audio), str(output))
        await run_checked(args, timeout_s=ASSEMBLE_TIMEOUT_S, binary=ffmpeg_path())
        await check_av_duration(output, fps)
        return
    joined = work_dir / "joined.mp4"
    await run_checked(
        build_assemble_command(str(list_path), str(audio), str(joined)),
        timeout_s=ASSEMBLE_TIMEOUT_S,
        binary=ffmpeg_path(),
    )
    await run_checked(
        build_video_cut_command(str(joined), str(output), video_cut),
        timeout_s=ASSEMBLE_TIMEOUT_S,
        binary=ffmpeg_path(),
    )
    await check_av_duration(output, fps)

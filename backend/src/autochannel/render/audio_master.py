"""Áudio mestre (ADR-004): normaliza a narração de cada cena, mede as fronteiras e mixa tudo.

As fronteiras saem do número de amostras (não do texto nem do MP3), então a soma bate com o áudio
real. O grafo de filtros é uma função pura: a lista de argumentos é testável por golden. Sem trilha,
é `concat → loudnorm`. Com trilha, a música entra com `sidechaincompress` (ducking pela narração).
A saída é FLAC (sem perda); o AAC só é gerado uma vez, na montagem final (F1-T19).

Junção com transição de vídeo (ADR-019): as duas narrações vizinhas se sobrepõem com `acrossfade`
de curva triangular (`tri`, ganho linear), com o número exato de amostras da sobreposição; as
peças chegam com as sobras já cortadas, então o total não muda. Junção sem transição é `concat`.
"""

import asyncio
from fractions import Fraction
from pathlib import Path

from autochannel.render.errors import RenderError
from autochannel.render.ffmpeg.binaries import ffmpeg_path
from autochannel.render.ffmpeg.run import ffprobe_json, run_checked

SAMPLE_RATE = 48_000
MIX_TIMEOUT_S = 600
NORMALIZE_TIMEOUT_S = 300
TRUE_PEAK_DBTP = -1.5
LOUDNESS_RANGE = 11
CROSSFADE_CURVE = "tri"  # ganho linear: a soma dos ganhos é 1 em toda a sobreposição

_QUIET = ["-hide_banner", "-loglevel", "error", "-y"]


def _fmt(value: float) -> str:
    return f"{value:g}"


def _fmt_seconds(value: float) -> str:
    """Segundos com µs de precisão: `:g` cortaria em 6 dígitos (5 ms de erro acima de 1000 s)."""
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def _faded_label(fade_in_s: float, fade_out_s: float, source: str) -> str:
    """Rótulo da trilha depois dos fades: `faded` se houve fade, senão a própria origem."""
    return "faded" if fade_in_s > 0 or fade_out_s > 0 else source


def _fades(total_s: float, fade_in_s: float, fade_out_s: float, *, source: str) -> str:
    """Trecho do grafo com `afade` de entrada e de saída. Vazio se não há fade."""
    if fade_in_s <= 0 and fade_out_s <= 0:
        return ""
    chain: list[str] = []
    if fade_in_s > 0:
        chain.append(f"afade=t=in:st=0:d={_fmt(fade_in_s)}")
    if fade_out_s > 0:
        start = max(0.0, total_s - fade_out_s)
        chain.append(f"afade=t=out:st={_fmt(start)}:d={_fmt(fade_out_s)}")
    return f"[{source}]{','.join(chain)}[faded];"


def _crossfade_chain(labels: list[str], overlaps: list[int]) -> tuple[str, list[str]]:
    """Junta com `acrossfade` as narrações vizinhas com sobreposição; devolve o trecho do grafo e
    os rótulos que sobram para o `concat` (sem sobreposição, o próprio `labels`)."""
    chain = ""
    groups = [labels[0]]
    for index, overlap in enumerate(overlaps, start=1):
        if overlap <= 0:
            groups.append(labels[index])
            continue
        joined = f"xf{index}"
        chain += (
            f"[{groups[-1]}][{labels[index]}]acrossfade=ns={overlap}"
            f":c1={CROSSFADE_CURVE}:c2={CROSSFADE_CURVE}[{joined}];"
        )
        groups[-1] = joined
    return chain, groups


def build_mix_args(
    narrations: list[str],
    output: str,
    *,
    total_s: float,
    loudness_lufs: float,
    music: str | None = None,
    music_volume: float = 0.25,
    duck_threshold: float = 0.05,
    duck_ratio: float = 8.0,
    fade_in_s: float = 0.0,
    fade_out_s: float = 0.0,
    narration_volumes: list[float] | None = None,
    crossfade_samples: list[int] | None = None,
) -> list[str]:
    """Argumentos completos do ffmpeg para o áudio mestre (sem executar nada).

    `crossfade_samples[i]` é a sobreposição (em amostras) entre a narração `i` e a `i + 1`; 0 (ou
    a lista ausente) é corte seco, com o mesmo grafo de sempre.
    """
    if not narrations:
        raise RenderError("o áudio mestre precisa de pelo menos uma narração")
    args = list(_QUIET)
    for path in narrations:
        args += ["-i", path]
    count = len(narrations)
    volumes = narration_volumes or [1.0] * count
    if len(volumes) != count:
        raise RenderError("há um volume para cada narração")
    # volume por cena (F3-T19): só as narrações com volume diferente de 1 ganham filtro
    volume_chain = "".join(
        f"[{i}:a]volume={_fmt(volumes[i])}[nv{i}];" for i in range(count) if volumes[i] != 1.0
    )
    labels = [f"nv{i}" if volumes[i] != 1.0 else f"{i}:a" for i in range(count)]
    overlaps = crossfade_samples or [0] * (count - 1)
    if len(overlaps) != count - 1:
        raise RenderError("há um crossfade para cada junção")
    crossfade_chain, labels = _crossfade_chain(labels, overlaps)
    volume_chain += crossfade_chain
    concat_inputs = "".join(f"[{label}]" for label in labels)
    count = len(labels)
    if music is None:
        graph = f"{volume_chain}{concat_inputs}concat=n={count}:v=0:a=1[narr];"
        graph += _fades(total_s, fade_in_s, fade_out_s, source="narr")
        final = _faded_label(fade_in_s, fade_out_s, "narr")
    else:
        args += ["-i", music]
        graph = (
            f"{volume_chain}{concat_inputs}concat=n={count}:v=0:a=1[narr];"
            "[narr]asplit=2[narr_a][narr_b];"
            f"[{len(narrations)}:a]aloop=loop=-1:size=2e9,volume={_fmt(music_volume)}[music];"
            f"[music][narr_a]sidechaincompress=threshold={_fmt(duck_threshold)}"
            f":ratio={_fmt(duck_ratio)}:attack=20:release=400[ducked];"
            "[narr_b][ducked]amix=inputs=2:duration=first:normalize=0[mix];"
        )
        graph += _fades(total_s, fade_in_s, fade_out_s, source="mix")
        final = _faded_label(fade_in_s, fade_out_s, "mix")
    graph += (
        f"[{final}]loudnorm=I={_fmt(loudness_lufs)}:TP={_fmt(TRUE_PEAK_DBTP)}"
        f":LRA={LOUDNESS_RANGE}[out]"
    )
    args += [
        "-filter_complex",
        graph,
        "-map",
        "[out]",
        "-t",
        _fmt_seconds(total_s),
        "-ar",
        str(SAMPLE_RATE),
        "-ac",
        "2",
        "-c:a",
        "flac",
        output,
    ]
    return args


async def normalize_to_wav(src: Path, dest: Path) -> None:
    """Narração de uma cena para WAV 48 kHz estéreo 16 bits (formato único da mixagem)."""
    await run_checked(
        [
            *_QUIET,
            "-i",
            str(src),
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(dest),
        ],
        timeout_s=NORMALIZE_TIMEOUT_S,
    )


async def _sample_count(path: Path) -> int:
    data = await ffprobe_json(path)
    stream = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if stream is None:
        raise RenderError(f"{path.name} não tem trilha de áudio")
    time_base = Fraction(str(stream["time_base"]))
    if time_base != Fraction(1, SAMPLE_RATE):
        raise RenderError(f"{path.name} não está normalizado a {SAMPLE_RATE} Hz")
    return int(stream["duration_ts"])


async def measure_sample_counts(wav_paths: list[Path]) -> list[int]:
    """Amostras de cada arquivo, medidas (não calculadas)."""
    return list(await asyncio.gather(*(_sample_count(path) for path in wav_paths)))


def boundaries_from_counts(counts: list[int]) -> list[float]:
    """Fronteiras acumuladas em segundos a partir das amostras de cada trecho."""
    boundaries = [0.0]
    total = 0
    for count in counts:
        total += count
        boundaries.append(total / SAMPLE_RATE)
    return boundaries


async def measure_scene_boundaries(wav_paths: list[Path]) -> list[float]:
    """Fronteiras acumuladas em segundos: [0, fim da cena 1, ...]. Exatas, por amostra."""
    return boundaries_from_counts(await measure_sample_counts(wav_paths))


async def mix_master(
    narrations: list[Path],
    output: Path,
    *,
    total_s: float,
    loudness_lufs: float,
    music: Path | None = None,
    music_volume: float = 0.25,
    duck_threshold: float = 0.05,
    duck_ratio: float = 8.0,
    fade_in_s: float = 0.0,
    fade_out_s: float = 0.0,
    narration_volumes: list[float] | None = None,
    crossfade_samples: list[int] | None = None,
) -> None:
    args = build_mix_args(
        [str(p) for p in narrations],
        str(output),
        total_s=total_s,
        duck_threshold=duck_threshold,
        duck_ratio=duck_ratio,
        fade_in_s=fade_in_s,
        fade_out_s=fade_out_s,
        narration_volumes=narration_volumes,
        crossfade_samples=crossfade_samples,
        loudness_lufs=loudness_lufs,
        music=str(music) if music is not None else None,
        music_volume=music_volume,
    )
    await run_checked(args, timeout_s=MIX_TIMEOUT_S, binary=ffmpeg_path())

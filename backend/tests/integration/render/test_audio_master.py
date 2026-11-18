from pathlib import Path

from autochannel.render.audio_master import (
    SAMPLE_RATE,
    measure_scene_boundaries,
    mix_master,
    normalize_to_wav,
)
from autochannel.render.ffmpeg.run import ffprobe_json, run_checked

TONES = [1.0, 1.5, 0.5]  # segundos
TOLERANCE_S = 0.001


async def _tone(path: Path, seconds: float, frequency: int = 440) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"sine=frequency={frequency}:duration={seconds}",
            "-ac",
            "1",
            str(path),
        ],
        timeout_s=60,
    )


async def _duration_s(path: Path) -> float:
    data = await ffprobe_json(path)
    return float(data["format"]["duration"])


async def test_boundaries_come_from_measured_samples(tmp_path: Path) -> None:
    wavs: list[Path] = []
    for index, seconds in enumerate(TONES):
        raw = tmp_path / f"raw-{index}.wav"
        wav = tmp_path / f"scene-{index}.wav"
        await _tone(raw, seconds)
        await normalize_to_wav(raw, wav)
        wavs.append(wav)

    boundaries = await measure_scene_boundaries(wavs)

    assert len(boundaries) == len(TONES) + 1
    expected = [0.0, 1.0, 2.5, 3.0]
    for got, want in zip(boundaries, expected, strict=True):
        assert abs(got - want) <= TOLERANCE_S


async def test_mix_without_music_keeps_the_narration_length(tmp_path: Path) -> None:
    wavs: list[Path] = []
    for index, seconds in enumerate(TONES):
        raw = tmp_path / f"raw-{index}.wav"
        wav = tmp_path / f"scene-{index}.wav"
        await _tone(raw, seconds)
        await normalize_to_wav(raw, wav)
        wavs.append(wav)
    output = tmp_path / "master.flac"

    await mix_master(wavs, output, total_s=sum(TONES), loudness_lufs=-14.0)

    assert abs(await _duration_s(output) - sum(TONES)) <= 1 / SAMPLE_RATE + TOLERANCE_S


async def test_mix_with_music_is_as_long_as_the_narration(tmp_path: Path) -> None:
    wavs: list[Path] = []
    for index, seconds in enumerate(TONES):
        raw = tmp_path / f"raw-{index}.wav"
        wav = tmp_path / f"scene-{index}.wav"
        await _tone(raw, seconds)
        await normalize_to_wav(raw, wav)
        wavs.append(wav)
    music = tmp_path / "music.wav"
    await _tone(music, 0.8, frequency=220)  # menor que a narração: o loop cobre o resto
    output = tmp_path / "master.flac"

    await mix_master(wavs, output, total_s=sum(TONES), loudness_lufs=-14.0, music=music)

    assert abs(await _duration_s(output) - sum(TONES)) <= 1 / SAMPLE_RATE + TOLERANCE_S

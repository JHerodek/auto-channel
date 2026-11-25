import json
import os
import struct
from pathlib import Path

from autochannel.render.proxies import (
    SPRITE_MAX_WIDTH,
    WAVE_MAX_BYTES,
    WAVE_SAMPLE_MS,
    WaveformBuilder,
    build_proxy_command,
    build_thumbnails_command,
    decimate,
    proxy_hash,
    sprite_selection,
    thumb_number,
    waveform_from_samples,
)

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "golden"


def _check_golden(name: str, args: list[str]) -> None:
    path = GOLDEN_DIR / f"{name}.json"
    if os.environ.get("UPDATE_GOLDEN") == "1" or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(args, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    assert args == json.loads(path.read_text(encoding="utf-8"))


def test_proxy_is_360_high_with_short_gop_and_no_audio() -> None:
    args = build_proxy_command("in.mp4", "out.mp4")
    assert args[args.index("-vf") + 1] == "fps=30,scale=-2:360,format=yuv420p"
    assert args[args.index("-g") + 1] == "15"
    assert "-an" in args
    _check_golden("proxy_360", args)


def test_proxy_hash_depends_on_the_source_hash() -> None:
    assert proxy_hash("a" * 64) != proxy_hash("b" * 64)
    assert proxy_hash("a" * 64) == proxy_hash("a" * 64)


def test_thumbnails_are_one_per_second() -> None:
    args = build_thumbnails_command("in.mp4", "sprite.jpg")
    assert "fps=1/1,scale=-2:90" in args[args.index("-vf") + 1]


def _peaks(wave: dict[str, object]) -> list[int]:
    peaks = wave["peaks"]
    assert isinstance(peaks, list)
    return [int(value) for value in peaks]


def test_constant_tone_has_equal_peaks_and_silence_is_zero() -> None:
    tone = [8000] * 4800  # 0,1 s a 48 kHz: duas janelas de 50 ms por dois blocos
    wave = waveform_from_samples(tone, 48000)
    assert len(set(_peaks(wave))) == 1
    silence = waveform_from_samples([0] * 4800, 48000)
    assert set(_peaks(silence)) == {0}


def test_waveform_is_decimated_when_too_large() -> None:
    samples = list(struct.unpack("<" + "h" * 48000 * 600, b"\x01\x00" * 48000 * 600))
    wave = waveform_from_samples(samples, 48000)
    assert len(json.dumps(wave)) <= 200 * 1024


def test_proxy_is_8_bit_420_at_the_profile_fps() -> None:
    """Fonte 10 bits ou 4:4:4 vira H.264 que o Chromium decodifica; fps igual ao do perfil."""
    args = build_proxy_command("in.mp4", "out.mp4", fps=25)

    assert args[args.index("-pix_fmt") + 1] == "yuv420p"
    assert args[args.index("-profile:v") + 1] == "high"
    assert args[args.index("-vf") + 1].startswith("fps=25,")
    assert proxy_hash("a" * 64, 25) != proxy_hash("a" * 64, 30)


def test_decimation_keeps_every_peak_and_doubles_the_window() -> None:
    peaks = [0] * (WAVE_MAX_BYTES // 4 + 10)
    peaks[1] = 255  # pico isolado numa janela ímpar: `peaks[::2]` o perderia
    peaks[-1] = 200

    wave = decimate(peaks, WAVE_SAMPLE_MS)

    out = wave["peaks"]
    assert isinstance(out, list)
    assert out[0] == 255
    assert out[-1] == 200
    assert wave["sample_ms"] == WAVE_SAMPLE_MS * 2
    assert len(out) * 4 <= WAVE_MAX_BYTES


def test_waveform_fed_in_odd_blocks_matches_one_block() -> None:
    samples = [((index * 37) % 65536) - 32768 for index in range(10_000)]
    pcm = struct.pack(f"<{len(samples)}h", *samples)
    whole = WaveformBuilder(8000)
    whole.feed(pcm)
    pieces = WaveformBuilder(8000)
    for start in range(0, len(pcm), 333):  # blocos ímpares cortam amostras ao meio
        pieces.feed(pcm[start : start + 333])

    assert pieces.result() == whole.result()
    assert whole.result() == waveform_from_samples(samples, 8000)


def test_sprite_strip_stays_under_the_jpeg_limit() -> None:
    step = sprite_selection(5000, 160)

    assert step > 1
    assert len(range(0, 5000, step)) * 160 <= SPRITE_MAX_WIDTH < 65535
    assert sprite_selection(4, 160) == 1


def test_thumbnails_sort_numerically_past_999() -> None:
    names = ["thumb_1000.jpg", "thumb_999.jpg", "thumb_2.jpg", "thumb_10.jpg"]

    assert sorted(names, key=thumb_number) == [
        "thumb_2.jpg",
        "thumb_10.jpg",
        "thumb_999.jpg",
        "thumb_1000.jpg",
    ]

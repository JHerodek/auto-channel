import json
import os
import struct
from pathlib import Path

from autochannel.render.proxies import (
    build_proxy_command,
    build_thumbnails_command,
    proxy_hash,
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
    assert "scale=-2:360" in args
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

"""Prévia fiel (F3-T21): o trecho renderizado tem os mesmos quadros do render final.

Dois segmentos (0-2 s e 2-4 s) são montados no render final, com o áudio mestre de 4 s. O trecho de
2 s a 4 s é renderizado de novo, a partir do mesmo recorte (o que o job de trecho faz), com o áudio
cortado. Os quadros decodificados têm de ser idênticos; o áudio tem de bater em até 1 quadro.
"""

import hashlib
from pathlib import Path

from autochannel.render.assemble import assemble
from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.render.ffmpeg.segment import count_frames, render_segment
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

FPS = 30
PROFILE = RenderProfile(width=640, height=360, fps=FPS)
HALF = 60  # quadros de cada metade (2 s a 30 fps)


async def _lavfi(path: Path, source: str) -> None:
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            source,
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        timeout_s=120,
    )


FRAME_BYTES = PROFILE.width * PROFILE.height * 3  # um quadro em rgb24


async def _raw_frames(path: Path) -> bytes:
    raw = await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-map",
            "0:v:0",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        timeout_s=300,
    )
    return raw.stdout


async def test_range_frames_are_identical_to_the_final_render(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    master = tmp_path / "master.wav"
    await _lavfi(clip, "testsrc=size=640x360:rate=30:duration=4")
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=4",
            str(master),
        ],
        timeout_s=120,
    )
    first = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=clip,
        in_s=0.0,
        motion="fit",
        frame_count=HALF,
        fps=FPS,
        clip_duration_s=4.0,
    )
    second = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=clip,
        in_s=2.0,
        motion="fit",
        frame_count=HALF,
        fps=FPS,
        clip_duration_s=4.0,
    )

    seg_a, seg_b = tmp_path / "a.mp4", tmp_path / "b.mp4"
    await render_segment(first, PROFILE, seg_a)
    await render_segment(second, PROFILE, seg_b)
    final = tmp_path / "final.mp4"
    await assemble([seg_a, seg_b], master, final, tmp_path, fps=FPS)

    # o trecho (2 s a 4 s) é renderizado de novo, do mesmo recorte, com o áudio cortado
    cut = tmp_path / "cut.flac"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(master),
            "-ss",
            "2.000000",
            "-t",
            "2.000000",
            "-c:a",
            "flac",
            str(cut),
        ],
        timeout_s=120,
    )
    seg_b_again = tmp_path / "b-again.mp4"
    await render_segment(second, PROFILE, seg_b_again)
    range_out = tmp_path / "range.mp4"
    await assemble([seg_b_again], cut, range_out, tmp_path, fps=FPS)

    assert await count_frames(range_out) == HALF
    # os quadros do trecho são os quadros de 2 s a 4 s do render final, byte a byte
    final_frames = await _raw_frames(final)
    range_frames = await _raw_frames(range_out)
    second_half = final_frames[HALF * FRAME_BYTES : (2 * HALF) * FRAME_BYTES]
    assert len(range_frames) == HALF * FRAME_BYTES
    assert hashlib.sha256(range_frames).hexdigest() == hashlib.sha256(second_half).hexdigest()

    probe = await ffprobe_json(range_out)
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert abs(float(audio["duration"]) - 2.0) <= 1 / FPS

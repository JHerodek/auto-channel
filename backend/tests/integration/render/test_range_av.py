"""Renderizar trecho com FFmpeg real (F3-T21, passo 2): 4 s viram 120 quadros, A/V alinhados.

Usa o mesmo corte do áudio mestre e a mesma montagem do job de trecho. O mestre é um tom de
7 s; o trecho é de 3 s a 7 s. Se o corte estiver deslocado, a duração do áudio não bate.
"""

from pathlib import Path

from autochannel.render.assemble import assemble
from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.render.ffmpeg.segment import count_frames, render_segment
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec

FPS = 30
RANGE_START_S = 3.0
RANGE_DURATION_S = 4.0


async def test_four_second_range_is_120_frames_with_aligned_audio(tmp_path: Path) -> None:
    clip = tmp_path / "clip.mp4"
    master = tmp_path / "master.wav"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc=size=1280x720:rate=30:duration=4",
            "-pix_fmt",
            "yuv420p",
            str(clip),
        ],
        timeout_s=120,
    )
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:duration=7",
            str(master),
        ],
        timeout_s=120,
    )
    # o mesmo corte do job: -ss/-t depois do -i, precisão de amostra
    cut = tmp_path / "audio-cut.flac"
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(master),
            "-ss",
            f"{RANGE_START_S:.6f}",
            "-t",
            f"{RANGE_DURATION_S:.6f}",
            "-c:a",
            "flac",
            str(cut),
        ],
        timeout_s=120,
    )
    spec = SceneSpec(
        clip_sha256="0" * 64,
        clip_path=clip,
        in_s=0.0,
        motion="fit",
        frame_count=120,
        fps=FPS,
        clip_duration_s=4.0,
    )
    segment = tmp_path / "segment.mp4"
    await render_segment(spec, RenderProfile(), segment)
    out = tmp_path / "range.mp4"

    await assemble([segment], cut, out, tmp_path, fps=FPS)  # já confere A/V (render.av_drift)

    assert await count_frames(out) == 120
    probe = await ffprobe_json(out)
    audio = next(s for s in probe["streams"] if s["codec_type"] == "audio")
    assert abs(float(audio["duration"]) - RANGE_DURATION_S) <= 1 / FPS

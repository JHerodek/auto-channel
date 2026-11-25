"""Montagem (F1-T19): comando de concat + mux e lista do demuxer."""

from pathlib import Path

from autochannel.render.assemble import (
    build_assemble_command,
    build_video_cut_command,
    concat_list_text,
)
from autochannel.render.timeline import VideoCut


def test_video_cut_command_keeps_one_filtergraph_for_the_whole_montage() -> None:
    """Golden (F3-T21): corte exato com `-reinit_filter 0`. Sem ele, um segmento com outra tag
    de cor reiniciava o filtergraph e o `trim` recomeçava a contar quadros (trecho curto)."""
    cut = VideoCut(offset_frames=27, frames=40, encode_args=["-c:v", "libx264"])

    assert build_video_cut_command("joined.mp4", "out.mp4", cut) == [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-reinit_filter",
        "0",
        "-i",
        "joined.mp4",
        "-vf",
        "trim=start_frame=27:end_frame=67,setpts=PTS-STARTPTS",
        "-map",
        "0:v:0",
        "-map",
        "0:a:0",
        "-c:v",
        "libx264",
        "-c:a",
        "copy",
        "-movflags",
        "+faststart",
        "out.mp4",
    ]


def test_assemble_command_copies_video_and_muxes_master_audio() -> None:
    args = build_assemble_command("concat_list.txt", "audio_master.flac", "out.mp4")

    assert args == [
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        "concat_list.txt",
        "-i",
        "audio_master.flac",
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
        "out.mp4",
    ]


def test_assemble_command_never_uses_shortest() -> None:
    args = build_assemble_command("l.txt", "a.flac", "o.mp4")

    assert "-shortest" not in args


def test_concat_list_keeps_timeline_order_with_absolute_paths(tmp_path: Path) -> None:
    first, second = tmp_path / "seg-1.mp4", tmp_path / "seg-2.mp4"

    text = concat_list_text([first, second])

    assert text == f"file '{first.resolve()}'\nfile '{second.resolve()}'\n"


def test_concat_list_escapes_single_quotes(tmp_path: Path) -> None:
    odd = tmp_path / "it's.mp4"

    text = concat_list_text([odd])

    assert "it'\\''s.mp4" in text

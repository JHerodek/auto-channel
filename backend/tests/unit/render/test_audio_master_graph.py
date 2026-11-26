import json
import os
from pathlib import Path

from autochannel.render.audio_master import build_mix_args

GOLDEN = Path(__file__).resolve().parents[2] / "golden" / "audio_master_with_music.json"
NARRATIONS = ["s0.wav", "s1.wav", "s2.wav"]


def test_without_music_is_concat_then_loudnorm() -> None:
    args = build_mix_args(NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0)

    graph = args[args.index("-filter_complex") + 1]
    assert graph == (
        "[0:a][1:a][2:a]concat=n=3:v=0:a=1[narr];[narr]loudnorm=I=-14:TP=-1.5:LRA=11[out]"
    )
    assert "sidechaincompress" not in graph


def test_music_adds_ducking_under_the_narration() -> None:
    args = build_mix_args(NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0, music="m.mp3")

    graph = args[args.index("-filter_complex") + 1]
    assert "sidechaincompress=threshold=0.05:ratio=8:attack=20:release=400" in graph
    assert "[3:a]aloop=loop=-1:size=2e9,volume=0.25[music]" in graph


def test_output_is_flac_48k_stereo_trimmed_to_narration_length() -> None:
    args = build_mix_args(NARRATIONS, "out.flac", total_s=3.5, loudness_lufs=-16.0)

    assert args[args.index("-t") + 1] == "3.5"
    assert args[args.index("-c:a") + 1] == "flac"
    assert args[args.index("-ar") + 1] == "48000"
    assert args[-1] == "out.flac"


def test_with_music_matches_the_golden_file() -> None:
    args = build_mix_args(
        NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0, music="m.mp3", music_volume=0.25
    )
    # Regerar só com UPDATE_GOLDEN=1 e revisão humana do diff.
    if os.environ.get("UPDATE_GOLDEN") == "1" or not GOLDEN.exists():
        GOLDEN.parent.mkdir(parents=True, exist_ok=True)
        GOLDEN.write_text(json.dumps(args, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert args == expected


def test_total_duration_keeps_microsecond_precision_for_long_videos() -> None:
    args = build_mix_args(NARRATIONS, "out.flac", total_s=1234.567891, loudness_lufs=-14.0)

    assert args[args.index("-t") + 1] == "1234.567891"


def test_fades_are_placed_at_the_edges_and_do_not_change_the_duration() -> None:
    args = build_mix_args(
        NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0, fade_in_s=1.5, fade_out_s=1.5
    )
    graph = args[args.index("-filter_complex") + 1]

    assert "afade=t=in:st=0:d=1.5" in graph
    assert "afade=t=out:st=1.5:d=1.5" in graph
    assert "[faded]loudnorm" in graph
    assert float(args[args.index("-t") + 1]) == 3.0  # a duração do arquivo é a mesma


def test_without_fades_the_graph_is_the_same_as_before() -> None:
    args = build_mix_args(NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0)
    graph = args[args.index("-filter_complex") + 1]

    assert "afade" not in graph
    assert "[narr]loudnorm" in graph


def test_ducking_uses_the_chosen_threshold_and_ratio() -> None:
    args = build_mix_args(
        NARRATIONS,
        "out.flac",
        total_s=3.0,
        loudness_lufs=-14.0,
        music="m.mp3",
        duck_threshold=0.1,
        duck_ratio=4.0,
    )
    graph = args[args.index("-filter_complex") + 1]

    assert "sidechaincompress=threshold=0.1:ratio=4" in graph


def test_only_the_narration_with_a_volume_change_gets_a_volume_filter() -> None:
    args = build_mix_args(
        NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0, narration_volumes=[1.0, 0.8, 1.0]
    )
    graph = args[args.index("-filter_complex") + 1]

    assert "[1:a]volume=0.8[nv1];" in graph
    assert "[nv1]" in graph  # o concat usa a narração ajustada
    assert graph.count("volume=") == 1


def test_narration_volumes_must_match_the_narrations() -> None:
    import pytest

    from autochannel.render.errors import RenderError

    with pytest.raises(RenderError):
        build_mix_args(
            NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0, narration_volumes=[1.0]
        )


def test_crossfade_joins_only_the_junctions_with_a_transition() -> None:
    """Transição entre 0 e 1 (1600 amostras de sobreposição) e corte seco entre 1 e 2."""
    args = build_mix_args(
        NARRATIONS,
        "out.flac",
        total_s=3.0,
        loudness_lufs=-14.0,
        narration_volumes=[1.0, 0.5, 1.0],
        crossfade_samples=[1600, 0],
    )

    graph = args[args.index("-filter_complex") + 1]
    assert graph == (
        "[1:a]volume=0.5[nv1];"
        "[0:a][nv1]acrossfade=ns=1600:c1=tri:c2=tri[xf1];"
        "[xf1][2:a]concat=n=2:v=0:a=1[narr];"
        "[narr]loudnorm=I=-14:TP=-1.5:LRA=11[out]"
    )


def test_consecutive_crossfades_chain_and_music_keeps_its_input_index() -> None:
    args = build_mix_args(
        NARRATIONS,
        "out.flac",
        total_s=3.0,
        loudness_lufs=-14.0,
        music="m.mp3",
        crossfade_samples=[800, 1600],
    )

    graph = args[args.index("-filter_complex") + 1]
    assert graph.startswith(
        "[0:a][1:a]acrossfade=ns=800:c1=tri:c2=tri[xf1];"
        "[xf1][2:a]acrossfade=ns=1600:c1=tri:c2=tri[xf2];"
        "[xf2]concat=n=1:v=0:a=1[narr];"
    )
    assert "[3:a]aloop=loop=-1:size=2e9" in graph


def test_zero_crossfades_keep_the_hard_cut_graph() -> None:
    plain = build_mix_args(NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0)
    zeros = build_mix_args(
        NARRATIONS, "out.flac", total_s=3.0, loudness_lufs=-14.0, crossfade_samples=[0, 0]
    )

    assert zeros == plain

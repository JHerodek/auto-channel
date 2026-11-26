"""ASS dos textos sobrepostos (F3-T12): golden por preset, campos do Format e fades nas emendas."""

import json
import os
from pathlib import Path

import pytest

from autochannel.render.captions import OVERLAY_FADE_FRAMES, write_ass
from autochannel.render.ffmpeg.segment import build_segment_args
from autochannel.render.hashing import segment_hash
from autochannel.render.overlays import OverlayCue, localize
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec
from autochannel.render.timeline import TextItem

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "golden"
PROFILE = RenderProfile(width=1280, height=720, fps=30)
FADE_MS = round(OVERLAY_FADE_FRAMES * 1000 / 30)


def _check_golden(path: Path, content: str) -> None:
    # Regerar só com UPDATE_GOLDEN=1 e revisão humana do diff.
    if os.environ.get("UPDATE_GOLDEN") == "1" or not path.exists():
        path.write_text(content, encoding="utf-8")
    assert content == path.read_text(encoding="utf-8")


def _style_fields(ass: str, name: str) -> dict[str, str]:
    """Campos de um `Style:` pelo nome do `Format:` da seção de estilos."""
    lines = ass.splitlines()
    styles_at = lines.index("[V4+ Styles]")
    names = [field.strip() for field in lines[styles_at + 1].removeprefix("Format:").split(",")]
    for line in lines[styles_at + 2 :]:
        if line.startswith(f"Style: {name},"):
            values = line.removeprefix("Style: ").split(",")
            assert len(values) == len(names), "Style com campos a mais ou a menos que o Format"
            return dict(zip(names, values, strict=True))
    raise AssertionError(f"estilo {name} ausente")


@pytest.mark.parametrize("preset", ["title", "lower_third", "caption_top"])
def test_overlay_ass_matches_the_golden_file(preset: str) -> None:
    cue = OverlayCue(start_s=0.5, end_s=2.0, text="3 ALIMENTOS", preset=preset)

    ass = write_ass([], PROFILE, overlays=[cue])

    _check_golden(GOLDEN_DIR / f"overlay_{preset}.ass", ass)


def test_every_style_line_has_the_fields_of_the_format() -> None:
    ass = write_ass([], PROFILE, overlays=[OverlayCue(0.0, 1.0, "x", "title")])

    for name in ("Default", "OverlayTitle", "OverlayLowerThird", "OverlayCaptionTop"):
        fields = _style_fields(ass, name)
        assert fields["MarginV"] == "48"  # 48 a 720p, não o "10"/"30" do BorderStyle colado


def test_lower_third_has_the_translucent_band() -> None:
    ass = write_ass([], PROFILE, overlays=[OverlayCue(0.0, 1.0, "x", "lower_third")])

    lower = _style_fields(ass, "OverlayLowerThird")
    assert lower["BorderStyle"] == "3"  # caixa opaca: a faixa
    assert lower["OutlineColour"] == "&H80000000"  # no libass a caixa tem a cor do contorno
    assert lower["Alignment"] == "1"
    assert _style_fields(ass, "OverlayTitle")["BorderStyle"] == "1"


def test_title_segment_command_matches_the_golden_file() -> None:
    spec = SceneSpec(
        clip_sha256="a" * 64,
        clip_path=Path("clip.mp4"),
        in_s=0.0,
        motion="fit",
        frame_count=102,
        fps=30,
        clip_duration_s=5.0,
        overlays=(OverlayCue(0.333333, 2.333333, "3 ALIMENTOS", "title"),),
    )

    args = build_segment_args(spec, PROFILE, "out.mp4", ass="seg.ass")

    assert args[args.index("-vf") + 1].endswith(",ass=seg.ass")
    path = GOLDEN_DIR / "segment_text_title.json"
    _check_golden(path, json.dumps(args, indent=2, ensure_ascii=False) + "\n")


def _text(start: int, count: int) -> TextItem:
    return TextItem(id="t1", start_frame=start, frame_count=count, text="Dica", preset="title")


def test_text_cut_at_a_seam_fades_only_at_its_real_edges() -> None:
    """Texto de 90 a 250 em clipes 0-102, 102-200 e 200-300: entra no 1º, sai no 3º."""
    text = _text(90, 160)

    first = localize([text], 0, 102, 30)[0]
    middle = localize([text], 102, 98, 30)[0]
    last = localize([text], 200, 100, 30)[0]

    assert (first.fade_in, first.fade_out) == (True, False)
    assert (middle.fade_in, middle.fade_out) == (False, False)
    assert (last.fade_in, last.fade_out) == (False, True)
    assert f"{{\\fad({FADE_MS},0)}}Dica" in write_ass([], PROFILE, overlays=[first])
    assert "\\fad" not in write_ass([], PROFILE, overlays=[middle])
    assert f"{{\\fad(0,{FADE_MS})}}Dica" in write_ass([], PROFILE, overlays=[last])


def test_text_inside_one_clip_fades_in_and_out() -> None:
    cue = localize([_text(10, 60)], 0, 102, 30)[0]

    assert f"{{\\fad({FADE_MS},{FADE_MS})}}Dica" in write_ass([], PROFILE, overlays=[cue])


def test_fade_flags_enter_the_segment_hash() -> None:
    def digest(fade_in: bool) -> str:
        cue = OverlayCue(0.0, 1.0, "Dica", "title", fade_in=fade_in)
        spec = SceneSpec(
            clip_sha256="a" * 64,
            clip_path=Path("clip.mp4"),
            in_s=0.0,
            motion="fit",
            frame_count=30,
            fps=30,
            clip_duration_s=5.0,
            overlays=(cue,),
        )
        return segment_hash(spec, PROFILE)

    assert digest(True) != digest(False)

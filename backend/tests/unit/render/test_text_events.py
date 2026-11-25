from autochannel.render.captions import OVERLAY_FADE_FRAMES, write_ass
from autochannel.render.overlays import localize
from autochannel.render.profile import RenderProfile
from autochannel.render.timeline import TextItem


def _text(start: int, count: int, text: str = "Dica 1", preset: str = "title") -> TextItem:
    return TextItem(
        id="t1",
        start_frame=start,
        frame_count=count,
        text=text,
        preset=preset,  # type: ignore[arg-type]
    )


def test_text_inside_one_clip_is_localized() -> None:
    cues = localize([_text(10, 60)], scene_start_frame=0, scene_frame_count=102, fps=30)
    assert len(cues) == 1
    assert round(cues[0].start_s, 2) == 0.33
    assert round(cues[0].end_s, 2) == 2.33


def test_text_crossing_two_clips_is_cut_per_segment() -> None:
    text = _text(90, 60)
    first = localize([text], scene_start_frame=0, scene_frame_count=102, fps=30)
    second = localize([text], scene_start_frame=102, scene_frame_count=111, fps=30)
    assert (round(first[0].start_s, 2), round(first[0].end_s, 2)) == (3.0, 3.4)
    assert (round(second[0].start_s, 2), round(second[0].end_s, 2)) == (0.0, 1.6)


def test_text_outside_the_clip_produces_nothing() -> None:
    assert localize([_text(300, 30)], scene_start_frame=0, scene_frame_count=102, fps=30) == []


def test_braces_and_backslashes_are_escaped_in_ass() -> None:
    cues = localize([_text(0, 30, text="a{b}c\\d")], 0, 102, 30)
    ass = write_ass([], RenderProfile(), overlays=cues)
    assert "a\\{b\\}c\\\u2060d" in ass


def test_overlay_dialogue_uses_a_preset_style_and_fade() -> None:
    cues = localize([_text(0, 30)], 0, 102, 30)
    ass = write_ass([], RenderProfile(), overlays=cues)
    fade = round(OVERLAY_FADE_FRAMES * 1000 / 30)
    assert "Style: OverlayTitle," in ass
    assert "\\fad(" + str(fade) + "," in ass

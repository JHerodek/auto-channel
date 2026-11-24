import uuid
from dataclasses import replace
from pathlib import Path

import pytest

from autochannel.render import hashing
from autochannel.render.captions import CAPTION_STYLE, caption_style_from_brand
from autochannel.render.hashing import segment_hash
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import CueSpec, SceneSpec
from autochannel.render.timeline import Caption, Clip, SceneEntry


def _entry(index: int, start_frame: int, **overrides: object) -> SceneEntry:
    values: dict[str, object] = {
        "scene_id": uuid.UUID(int=index + 1),
        "index": index,
        "start_frame": start_frame,
        "frame_count": 102,
        "clip": Clip(asset_id=uuid.UUID(int=99), in_s=0.0, motion="fit"),
        "captions": [Caption(start_s=0.0, end_s=1.4, text="Olá, tudo bem?")],
    }
    values.update(overrides)
    return SceneEntry(**values)  # type: ignore[arg-type]


def _spec(entry: SceneEntry, fps: int = 30) -> SceneSpec:
    return SceneSpec.from_entry(
        entry,
        clip_sha256="b" * 64,
        clip_path=Path("clip.mp4"),
        clip_duration_s=5.0,
        fps=fps,
    )


def test_moving_a_scene_keeps_the_same_hash() -> None:
    profile = RenderProfile()
    first = _spec(_entry(index=0, start_frame=0))
    moved = _spec(_entry(index=4, start_frame=213))

    assert segment_hash(first, profile) == segment_hash(moved, profile)


def test_changing_the_frame_count_changes_the_hash() -> None:
    profile = RenderProfile()
    base = _spec(_entry(index=0, start_frame=0))
    longer = _spec(_entry(index=0, start_frame=0, frame_count=111))

    assert segment_hash(base, profile) != segment_hash(longer, profile)


def test_changing_a_caption_changes_the_hash() -> None:
    profile = RenderProfile()
    base = _spec(_entry(index=0, start_frame=0))
    edited_caption = Caption(start_s=0.0, end_s=1.4, text="Oi!")
    edited = _spec(_entry(index=0, start_frame=0, captions=[edited_caption]))

    assert segment_hash(base, profile) != segment_hash(edited, profile)


def test_changing_the_profile_changes_the_hash() -> None:
    spec = _spec(_entry(index=0, start_frame=0))

    assert segment_hash(spec, RenderProfile()) != segment_hash(spec, RenderProfile(fps=25))


def test_cue_list_is_part_of_the_spec_identity() -> None:
    spec = _spec(_entry(index=0, start_frame=0))
    with_cue = replace(spec, captions=(CueSpec(0.0, 1.0, "x"),))

    assert segment_hash(spec, RenderProfile()) != segment_hash(with_cue, RenderProfile())


def test_ken_burns_recipe_version_invalidates_cached_image_segments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = RenderProfile()
    image = _spec(
        _entry(
            0,
            0,
            clip=Clip(asset_id=uuid.UUID(int=99), in_s=0.0, motion="ken_burns"),
        )
    )
    video = _spec(_entry(0, 0))
    before = (segment_hash(image, profile), segment_hash(video, profile))

    monkeypatch.setattr(hashing, "KEN_BURNS_RECIPE_VERSION", 99)

    assert segment_hash(image, profile) != before[0]
    assert segment_hash(video, profile) == before[1]


def test_effective_caption_style_is_part_of_the_hash_of_captioned_scenes() -> None:
    profile = RenderProfile()
    spec = _spec(_entry(index=0, start_frame=0))
    branded = caption_style_from_brand({"text": "#ff0000"}, None)
    other_font = caption_style_from_brand(None, {"caption": "Roboto Slab"})

    default = segment_hash(spec, profile)
    assert default == segment_hash(spec, profile, CAPTION_STYLE)
    assert segment_hash(spec, profile, branded) != default
    assert segment_hash(spec, profile, other_font) != default
    assert segment_hash(spec, profile, branded) == segment_hash(
        spec, profile, caption_style_from_brand({"text": "#ff0000"}, None)
    )


def test_caption_style_does_not_touch_the_hash_of_scenes_without_captions() -> None:
    profile = RenderProfile()
    spec = _spec(_entry(index=0, start_frame=0, captions=[]))
    branded = caption_style_from_brand({"text": "#ff0000"}, None)

    assert segment_hash(spec, profile, branded) == segment_hash(spec, profile)


def test_caption_style_version_invalidates_cached_captioned_segments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    spec = _spec(_entry(index=0, start_frame=0))
    before = segment_hash(spec, RenderProfile())

    monkeypatch.setattr(hashing, "CAPTION_STYLE_VERSION", 99)

    assert segment_hash(spec, RenderProfile()) != before


def _scene_digests(texts: dict[str, str], profile: RenderProfile) -> dict[str, str]:
    names = ["P", "A", "B", "C"]
    digests: dict[str, str] = {}
    for index, name in enumerate(names):
        entry = _entry(
            index=index,
            start_frame=0,
            captions=[Caption(start_s=0.0, end_s=1.4, text=texts[name])],
        )
        digests[name] = segment_hash(_spec(entry), profile)
    return digests


def _junction_digests(scenes: dict[str, str], profile: RenderProfile) -> dict[tuple[str, str], str]:
    pairs = [("P", "A"), ("A", "B"), ("B", "C")]
    return {
        pair: hashing.junction_hash(scenes[pair[0]], scenes[pair[1]], 16, "fade", profile)
        for pair in pairs
    }


def test_editing_a_changes_exactly_a_and_its_two_junctions() -> None:
    profile = RenderProfile()
    texts = {"P": "Primeiro.", "A": "Segundo.", "B": "Terceiro.", "C": "Quarto."}
    before_scenes = _scene_digests(texts, profile)
    before_junctions = _junction_digests(before_scenes, profile)

    edited = {**texts, "A": "Segundo, editado."}
    after_scenes = _scene_digests(edited, profile)
    after_junctions = _junction_digests(after_scenes, profile)

    changed_scenes = [name for name in before_scenes if before_scenes[name] != after_scenes[name]]
    changed_junctions = [
        pair for pair in before_junctions if before_junctions[pair] != after_junctions[pair]
    ]
    assert changed_scenes == ["A"]
    assert changed_junctions == [("P", "A"), ("A", "B")]
    assert len(changed_scenes) + len(changed_junctions) == 3


def test_junction_hash_depends_on_duration_and_transition() -> None:
    profile = RenderProfile()
    assert hashing.junction_hash("a", "b", 16, "fade", profile) != hashing.junction_hash(
        "a", "b", 15, "fade", profile
    )
    assert hashing.junction_hash("a", "b", 16, "fade", profile) != hashing.junction_hash(
        "a", "b", 16, "wipeleft", profile
    )

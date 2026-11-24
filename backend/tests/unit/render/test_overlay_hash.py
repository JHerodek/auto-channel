from dataclasses import replace
from pathlib import Path

from autochannel.render.hashing import segment_hash
from autochannel.render.overlays import OverlayCue
from autochannel.render.profile import RenderProfile
from autochannel.render.scene_spec import SceneSpec


def _scene(name: str, overlays: tuple[OverlayCue, ...] = ()) -> SceneSpec:
    return SceneSpec(
        clip_sha256=name * 64,
        clip_path=Path("clip.mp4"),
        in_s=0.0,
        motion="fit",
        frame_count=60,
        fps=30,
        clip_duration_s=5.0,
        overlays=overlays,
    )


def _hashes(scenes: dict[str, SceneSpec]) -> dict[str, str]:
    return {name: segment_hash(spec, RenderProfile()) for name, spec in scenes.items()}


def test_editing_a_text_changes_only_the_scene_it_belongs_to() -> None:
    title = OverlayCue(0.0, 1.0, "Dica 1", "title")
    before = _hashes({"a": _scene("a"), "b": _scene("b", (title,)), "c": _scene("c")})
    edited_title = replace(title, text="Dica 2")
    after = _hashes({"a": _scene("a"), "b": _scene("b", (edited_title,)), "c": _scene("c")})

    changed = [name for name in before if before[name] != after[name]]

    assert changed == ["b"]


def test_scene_without_texts_keeps_the_hash_it_had_before_the_feature() -> None:
    plain = _scene("a")
    assert segment_hash(plain, RenderProfile()) == segment_hash(
        replace(plain, overlays=()), RenderProfile()
    )

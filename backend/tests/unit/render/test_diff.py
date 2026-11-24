import uuid

from autochannel.render.diff import plan_render, summarize
from autochannel.render.profile import RenderProfile
from autochannel.render.timeline import (
    Caption,
    Clip,
    SceneEntry,
    Timeline,
    TimelineAudio,
    TimelineProfile,
)

PROFILE = RenderProfile()
AUDIO = uuid.uuid4()
SHA = {"a": "1" * 64, "b": "2" * 64, "c": "3" * 64}
ASSETS = {key: uuid.uuid4() for key in SHA}
SHA_BY_ASSET = {ASSETS[key]: sha for key, sha in SHA.items()}
SCENE_IDS = {"A": uuid.uuid4(), "B": uuid.uuid4(), "C": uuid.uuid4()}


def _entry(name: str, frames: int, text: str | None = None, in_s: float = 0.0) -> SceneEntry:
    captions = [Caption(start_s=0.0, end_s=1.0, text=text)] if text else []
    return SceneEntry(
        scene_id=SCENE_IDS[name],
        index=0,
        start_frame=0,
        frame_count=frames,
        clip=Clip(asset_id=ASSETS[name.lower()], in_s=in_s, motion="fit"),
        captions=captions,
    )


def _timeline(entries: list[SceneEntry]) -> Timeline:
    placed: list[SceneEntry] = []
    start = 0
    for index, entry in enumerate(entries):
        placed.append(entry.model_copy(update={"index": index, "start_frame": start}))
        start += entry.frame_count
    return Timeline(
        profile=TimelineProfile(width=1280, height=720, fps=30),
        audio=TimelineAudio(asset_id=AUDIO, duration_s=start / 30),
        scenes=placed,
        total_frames=start,
    )


def _hashes(timeline: Timeline) -> set[str]:
    return {
        plan.segment_hash
        for plan in plan_render(timeline, PROFILE, set(), clip_sha256_by_asset=SHA_BY_ASSET)
    }


def _to_render(timeline: Timeline, known: set[str]) -> int:
    plans = plan_render(timeline, PROFILE, known, clip_sha256_by_asset=SHA_BY_ASSET)
    return summarize(plans)["to_render"]


def test_first_render_renders_every_scene() -> None:
    first = _timeline([_entry("A", 102), _entry("B", 111), _entry("C", 87)])
    assert _to_render(first, set()) == 3


def test_moving_scenes_renders_nothing() -> None:
    first = _timeline([_entry("A", 102), _entry("B", 111), _entry("C", 87)])
    moved = _timeline([_entry("B", 111), _entry("A", 102), _entry("C", 87)])
    assert _to_render(moved, _hashes(first)) == 0


def test_editing_one_caption_renders_only_that_scene() -> None:
    first = _timeline([_entry("A", 102), _entry("B", 111, "Oi"), _entry("C", 87)])
    edited = _timeline([_entry("A", 102), _entry("B", 111, "Olá"), _entry("C", 87)])
    assert _to_render(edited, _hashes(first)) == 1


def test_trimming_a_clip_renders_only_that_scene() -> None:
    first = _timeline([_entry("A", 102), _entry("B", 111), _entry("C", 87)])
    trimmed = _timeline([_entry("A", 92), _entry("B", 111), _entry("C", 87)])
    assert _to_render(trimmed, _hashes(first)) == 1


def test_summary_counts_cached_and_total() -> None:
    first = _timeline([_entry("A", 102), _entry("B", 111)])
    plans = plan_render(first, PROFILE, _hashes(first), clip_sha256_by_asset=SHA_BY_ASSET)
    assert summarize(plans) == {"total": 2, "to_render": 0, "cached": 2}

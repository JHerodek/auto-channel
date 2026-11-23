import uuid

from autochannel.render.diff import SegmentPlan, plan_render
from autochannel.render.profile import RenderProfile
from autochannel.render.timeline import (
    Caption,
    Clip,
    SceneEntry,
    Timeline,
    TimelineAudio,
    TimelineProfile,
    Transition,
)

FPS = 30
NAMES = ["P", "A", "B", "C"]


def _timeline(captions_a: list[Caption]) -> tuple[Timeline, dict[uuid.UUID, str]]:
    fade = Transition(kind="fade", duration_s=15 / FPS)
    scenes: list[SceneEntry] = []
    sha: dict[uuid.UUID, str] = {}
    for index, name in enumerate(NAMES):
        asset = uuid.UUID(int=100 + index)
        sha[asset] = f"{index}" * 64
        captions = captions_a if name == "A" else [Caption(start_s=0.5, end_s=1.0, text=name)]
        scenes.append(
            SceneEntry(
                scene_id=uuid.UUID(int=index + 1),
                index=index,
                start_frame=index * 102,
                frame_count=102,
                clip=Clip(asset_id=asset, in_s=0.0, motion="fit"),
                captions=captions,
                transition_out=fade if index < len(NAMES) - 1 else None,
            )
        )
    timeline = Timeline(
        profile=TimelineProfile(width=1280, height=720, fps=FPS),
        audio=TimelineAudio(asset_id=uuid.UUID(int=7), duration_s=len(NAMES) * 102 / FPS),
        scenes=scenes,
        total_frames=len(NAMES) * 102,
    )
    return timeline, sha


def _plans(timeline: Timeline, sha: dict[uuid.UUID, str]) -> dict[tuple[str, str, str], str]:
    names = {uuid.UUID(int=index + 1): name for index, name in enumerate(NAMES)}
    plans: list[SegmentPlan] = plan_render(
        timeline,
        RenderProfile(),
        set(),
        clip_sha256_by_asset={
            uuid.UUID(int=100 + i): sha[uuid.UUID(int=100 + i)] for i in range(4)
        },
    )
    keyed: dict[tuple[str, str, str], str] = {}
    for plan in plans:
        target = names[plan.to_scene_id] if plan.to_scene_id else ""
        keyed[(plan.kind, names[plan.scene_id], target)] = plan.segment_hash
    return keyed


def test_editing_a_caption_in_a_changes_a_and_its_two_junctions_only() -> None:
    before_timeline, sha = _timeline([Caption(start_s=0.5, end_s=1.0, text="Primeiro")])
    after_timeline, _ = _timeline([Caption(start_s=0.5, end_s=1.0, text="Primeiro, editado")])

    before = _plans(before_timeline, sha)
    after = _plans(after_timeline, sha)

    changed = sorted(key for key in before if before[key] != after[key])
    assert changed == [("junction", "A", "B"), ("junction", "P", "A"), ("scene", "A", "")]
    assert len(before) == 7  # 4 cenas aparadas + 3 junções

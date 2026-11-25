import uuid

from autochannel.render.diff import SegmentPlan, plan_render
from autochannel.render.profile import RenderProfile
from autochannel.render.timeline import (
    Caption,
    Clip,
    SceneEntry,
    TextItem,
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


def test_editing_only_a_caption_in_a_changes_a_and_not_its_junctions() -> None:
    """Regressão: o hash de J usava o digest completo de A (legendas incluídas), mas J não queima
    legenda; mexer só na legenda de A re-renderizava as duas junções vizinhas à toa."""
    before_timeline, sha = _timeline([Caption(start_s=0.5, end_s=1.0, text="Primeiro")])
    after_timeline, _ = _timeline([Caption(start_s=0.5, end_s=1.0, text="Primeiro, editado")])

    before = _plans(before_timeline, sha)
    after = _plans(after_timeline, sha)

    changed = sorted(key for key in before if before[key] != after[key])
    assert changed == [("scene", "A", "")]
    assert len(before) == 7  # 4 cenas aparadas + 3 junções


def test_changing_the_clip_of_a_changes_a_and_its_two_junctions_only() -> None:
    timeline, sha = _timeline([Caption(start_s=0.5, end_s=1.0, text="Primeiro")])
    before = _plans(timeline, sha)

    new_clip = {**sha, uuid.UUID(int=101): "f" * 64}  # outro clipe na cena A
    after = _plans(timeline, new_clip)

    changed = sorted(key for key in before if before[key] != after[key])
    assert changed == [("junction", "A", "B"), ("junction", "P", "A"), ("scene", "A", "")]


def test_trimming_the_in_point_of_a_changes_a_and_its_two_junctions_only() -> None:
    timeline, sha = _timeline([Caption(start_s=0.5, end_s=1.0, text="Primeiro")])
    before = _plans(timeline, sha)

    scenes = list(timeline.scenes)
    scenes[1] = scenes[1].model_copy(
        update={"clip": scenes[1].clip.model_copy(update={"in_s": 1.0})}
    )
    after = _plans(timeline.model_copy(update={"scenes": scenes}), sha)

    changed = sorted(key for key in before if before[key] != after[key])
    assert changed == [("junction", "A", "B"), ("junction", "P", "A"), ("scene", "A", "")]


def test_split_halves_with_the_same_scene_id_stay_separate_pieces() -> None:
    # O editor divide um clipe em duas metades que compartilham o scene_id (F3-T13).
    fade = Transition(kind="fade", duration_s=16 / FPS)
    shared = uuid.UUID(int=1)
    first = SceneEntry(
        scene_id=shared,
        index=0,
        start_frame=0,
        frame_count=60,
        clip=Clip(asset_id=uuid.UUID(int=100), in_s=0.0, motion="fit"),
        transition_out=fade,
    )
    second = SceneEntry(
        scene_id=shared,
        index=1,
        start_frame=60,
        frame_count=60,
        clip=Clip(asset_id=uuid.UUID(int=100), in_s=2.0, motion="fit"),
    )
    timeline = Timeline(
        profile=TimelineProfile(width=1280, height=720, fps=FPS),
        audio=TimelineAudio(asset_id=uuid.UUID(int=7), duration_s=120 / FPS),
        scenes=[first, second],
        total_frames=120,
    )
    sha = {uuid.UUID(int=100): "a" * 64}

    plans = plan_render(timeline, RenderProfile(), set(), clip_sha256_by_asset=sha)

    assert [plan.kind for plan in plans] == ["scene", "junction", "scene"]
    assert len({plan.segment_hash for plan in plans}) == 3


def test_adding_an_overlay_text_changes_only_the_scene_it_covers() -> None:
    """Regressão (F3-T02/T12): o plano ignorava `timeline.texts` e reaproveitava o segmento."""
    timeline, sha = _timeline([Caption(start_s=0.5, end_s=1.0, text="Primeiro")])
    before = _plans(timeline, sha)

    texted = timeline.model_copy(
        update={
            "texts": [
                TextItem(id="t1", start_frame=110, frame_count=40, text="Título", preset="title")
            ]
        }
    )
    after = _plans(texted, sha)

    changed = sorted(key for key in before if before[key] != after[key])
    assert changed == [("scene", "A", "")]  # texto cai só na cena A; junção não queima texto

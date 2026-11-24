import pytest

from autochannel.pipeline.retention import (
    Marker,
    drop_per_scene,
    retention_at,
    scene_markers,
)

# Vídeo de 300 s com três cenas: [0, 45), [45, 150), [150, 300).
BOUNDARIES = [
    {"scene_id": "s1", "start_s": 0.0, "end_s": 45.0},
    {"scene_id": "s2", "start_s": 45.0, "end_s": 150.0},
    {"scene_id": "s3", "start_s": 150.0, "end_s": 300.0},
]
# Curva (razão, retenção): 0,82 em 15% (45 s) e 0,55 em 50% (150 s).
CURVE = [(0.0, 1.0), (0.15, 0.82), (0.5, 0.55), (1.0, 0.4)]


def test_scene_markers_converts_seconds_to_ratio() -> None:
    markers = scene_markers(BOUNDARIES, duration_s=300.0)

    assert [marker.scene_id for marker in markers] == ["s1", "s2", "s3"]
    assert [round(marker.start_ratio, 2) for marker in markers] == [0.0, 0.15, 0.5]


def test_drop_of_scene_two_is_0_27_in_the_example() -> None:
    drops = drop_per_scene(CURVE, scene_markers(BOUNDARIES, duration_s=300.0))
    scene_two = next(drop for drop in drops if drop.scene_id == "s2")

    assert scene_two.retention_at_start == pytest.approx(0.82)
    assert scene_two.retention_at_end == pytest.approx(0.55)
    assert scene_two.drop == pytest.approx(0.27)


def test_empty_curve_returns_no_drops() -> None:
    assert drop_per_scene([], scene_markers(BOUNDARIES, duration_s=300.0)) == []


def test_no_markers_returns_no_drops() -> None:
    assert drop_per_scene(CURVE, []) == []


def test_scene_with_single_curve_point_does_not_divide_by_zero() -> None:
    markers = [Marker(scene_id="only", start_s=0.0, start_ratio=0.0)]
    drops = drop_per_scene([(0.5, 0.7)], markers)

    assert len(drops) == 1
    assert drops[0].drop == pytest.approx(0.0)


def test_retention_at_interpolates_between_points() -> None:
    assert retention_at(CURVE, 0.325) == pytest.approx((0.82 + 0.55) / 2)


def test_duration_zero_gives_no_markers() -> None:
    assert scene_markers(BOUNDARIES, duration_s=0.0) == []

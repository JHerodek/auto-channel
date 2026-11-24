"""Curva de retenção alinhada às cenas (F4-T02b): exemplos da ficha, sem banco."""

import pytest

from autochannel.pipeline.retention import drop_per_scene, scene_markers, value_at


def _curve() -> list[float]:
    """100 pontos (razão 0,01 a 1,00). Só os pontos dos exemplos importam; o resto cai devagar."""
    curve = [round(1.0 - 0.002 * i, 4) for i in range(100)]
    curve[14] = 0.82  # razão 0,15 (45 s de 300 s)
    curve[49] = 0.55  # razão 0,50 (150 s de 300 s)
    return curve


def _scenes() -> list[dict[str, object]]:
    # Fronteiras [0, 45, 150, 300] → três cenas, a última termina em 300 s.
    return [
        {"scene_id": "11111111-1111-1111-1111-111111111111", "start_s": 0.0},
        {"scene_id": "22222222-2222-2222-2222-222222222222", "start_s": 45.0},
        {"scene_id": "33333333-3333-3333-3333-333333333333", "start_s": 150.0},
    ]


def test_markers_convert_seconds_into_ratios_of_the_duration() -> None:
    markers = scene_markers(_scenes(), 300.0)
    assert [m.index for m in markers] == [1, 2, 3]
    assert [round(m.start_ratio, 2) for m in markers] == [0.0, 0.15, 0.5]


def test_the_drop_of_scene_two_is_082_minus_055() -> None:
    drops = drop_per_scene(_curve(), scene_markers(_scenes(), 300.0))
    scene_two = drops[1]
    assert scene_two.scene_id == "22222222-2222-2222-2222-222222222222"
    assert scene_two.retention_at_start == pytest.approx(0.82)
    assert scene_two.retention_at_end == pytest.approx(0.55)
    assert scene_two.drop == pytest.approx(0.27)


def test_empty_curve_gives_no_drops() -> None:
    assert drop_per_scene([], scene_markers(_scenes(), 300.0)) == []


def test_zero_duration_gives_no_markers() -> None:
    assert scene_markers(_scenes(), 0.0) == []


def test_a_one_point_curve_does_not_divide_by_zero() -> None:
    drops = drop_per_scene([0.7], scene_markers(_scenes(), 300.0))
    assert len(drops) == 3
    assert all(d.drop == 0.0 for d in drops)


def test_value_at_clamps_to_the_curve_edges() -> None:
    curve = [0.9, 0.8]
    assert value_at(curve, 0.0) == 0.9
    assert value_at(curve, 1.0) == 0.8
    assert value_at([], 0.5) is None

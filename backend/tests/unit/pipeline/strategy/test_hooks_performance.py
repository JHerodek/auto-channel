import pytest

from autochannel.pipeline.strategy.hooks import (
    HookSample,
    retention_at_seconds,
    top_examples,
    type_stats,
)

QUESTION = "Você já acordou cansado?"
STATISTIC = "80% das pessoas dormem mal"


def _by_type(samples: list[HookSample]) -> dict[str, object]:
    return {stat.hook_type: stat for stat in type_stats(samples)}


def test_question_mean_with_three_samples() -> None:
    samples = [
        HookSample(QUESTION, 0.52, None),
        HookSample(QUESTION + " Sério?", 0.48, None),
        HookSample("Você já pensou nisso?", 0.56, None),
    ]
    stat = _by_type(samples)["question"]
    assert stat.sample_size == 3  # type: ignore[attr-defined]
    assert stat.enough_data is True  # type: ignore[attr-defined]
    assert stat.mean_avg_view_pct == pytest.approx(0.52)  # type: ignore[attr-defined]


def test_fewer_than_three_samples_hide_means() -> None:
    samples = [HookSample(STATISTIC, 0.40, 0.7), HookSample("80% dos casos", 0.44, 0.6)]
    stat = _by_type(samples)["statistic"]
    assert stat.sample_size == 2  # type: ignore[attr-defined]
    assert stat.enough_data is False  # type: ignore[attr-defined]
    assert stat.mean_avg_view_pct is None  # type: ignore[attr-defined]
    assert stat.mean_retention_15s is None  # type: ignore[attr-defined]


def test_retention_mean_ignores_missing_curves() -> None:
    samples = [
        HookSample(QUESTION, 0.5, 0.6),
        HookSample(QUESTION, 0.5, None),
        HookSample(QUESTION, 0.5, 0.8),
    ]
    stat = _by_type(samples)["question"]
    assert stat.mean_retention_15s == pytest.approx(0.7)  # type: ignore[attr-defined]


def test_type_stats_always_lists_every_type_in_order() -> None:
    assert [s.hook_type for s in type_stats([])] == ["question", "statistic", "story", "claim"]
    assert all(s.sample_size == 0 for s in type_stats([]))


def test_top_examples_sorted_by_view_pct_and_limited() -> None:
    samples = [HookSample(f"gancho {i}", i / 10, None) for i in range(7)]
    top = top_examples(samples, limit=3)
    assert [s.text for s in top] == ["gancho 6", "gancho 5", "gancho 4"]


def test_retention_at_15_seconds_uses_ratio() -> None:
    curve = [1.0, 0.9, 0.8, 0.7]  # ponto i cobre a razão (i+1)/N
    # 15 s de 60 s = razão 0,25 → índice 0 → 1,0 ... 30 s de 60 = 0,5 → índice 1 → 0,9
    assert retention_at_seconds(curve, 60.0, 30.0) == pytest.approx(0.9)
    assert retention_at_seconds(curve, 15.0, 15.0) is None  # vídeo não passa de 15 s
    assert retention_at_seconds([], 60.0, 15.0) is None

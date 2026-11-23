import pytest

from autochannel.system.benchmark import BenchResult, recommend_profile

BIG = {"cpu_count": 12, "ram_gb": 16.0}


@pytest.mark.parametrize(
    ("factor", "specs", "encoders", "expected"),
    [
        (
            0.5,
            BIG,
            set(),
            {"resolution": "720p", "preset": "ultrafast", "slots": 1, "encoder": "libx264"},
        ),
        (
            1.2,
            BIG,
            set(),
            {"resolution": "720p", "preset": "veryfast", "slots": 1, "encoder": "libx264"},
        ),
        (
            3.0,
            BIG,
            set(),
            {"resolution": "1080p", "preset": "veryfast", "slots": 2, "encoder": "libx264"},
        ),
        (
            1.2,
            BIG,
            {"h264_nvenc"},
            {"resolution": "720p", "preset": "veryfast", "slots": 1, "encoder": "h264_nvenc"},
        ),
    ],
)
def test_recommendation_table(
    factor: float, specs: dict[str, float], encoders: set[str], expected: dict[str, object]
) -> None:
    result = BenchResult(realtime_factor=factor, **specs)  # type: ignore[arg-type]
    assert recommend_profile(result, encoders) == expected


def test_fast_cpu_without_enough_ram_stays_at_720p() -> None:
    result = BenchResult(realtime_factor=3.0, cpu_count=8, ram_gb=8.0)
    assert recommend_profile(result, set())["resolution"] == "720p"


def test_never_recommends_more_than_two_slots() -> None:
    result = BenchResult(realtime_factor=50.0, cpu_count=64, ram_gb=128.0)
    assert recommend_profile(result, set())["slots"] == 2

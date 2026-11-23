from pathlib import Path

from autochannel.system.benchmark import hardware_info, run_encode_benchmark


async def test_encode_benchmark_measures_a_positive_realtime_factor(tmp_path: Path) -> None:
    factor = await run_encode_benchmark(tmp_path, seconds=1)

    assert factor > 0
    assert (tmp_path / "bench.mp4").stat().st_size > 0


def test_hardware_info_reports_cores_and_ram() -> None:
    cpu_count, ram_gb = hardware_info()

    assert cpu_count >= 1
    assert ram_gb > 0

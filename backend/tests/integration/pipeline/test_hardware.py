"""Job `system.hardware` (F2-T03): relatório dos encoders que a máquina usa de verdade."""

import pytest

from autochannel.pipeline.hardware import SUPPORTED_ORDER, hardware_report


def test_report_has_every_supported_encoder_and_marks_the_missing_as_false() -> None:
    report = hardware_report(frozenset({"libx264", "h264_qsv"}))

    assert list(report) == SUPPORTED_ORDER
    assert report == {"libx264": True, "h264_nvenc": False, "h264_qsv": True, "h264_amf": False}


def test_report_without_hardware_keeps_libx264_true() -> None:
    assert hardware_report(frozenset({"libx264"}))["libx264"] is True


@pytest.mark.parametrize("available", [frozenset(), frozenset({"h264_nvenc"})])
def test_libx264_is_always_reported_as_available_software_fallback(
    available: frozenset[str],
) -> None:
    # O render sempre cai em libx264 (ADR-004), então o relatório nunca o dá como indisponível.
    assert hardware_report(available)["libx264"] is True

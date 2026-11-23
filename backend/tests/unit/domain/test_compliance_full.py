"""Conformidade completa (F3-T10): licença de trilha, originalidade e afiliados."""

import pytest

from autochannel.domain.compliance import CheckStatus, ComplianceFacts, evaluate


def _facts(**overrides: object) -> ComplianceFacts:
    values: dict[str, object] = {
        "has_ai_scene": False,
        "synthetic_content": False,
        "uses_synthetic_voice": False,
        "synthetic_reviewed": True,
        "kids_answered": True,
        "made_for_kids": False,
        "niche_requires_disclaimer": False,
        "disclaimer_in_description": False,
        "has_attribution_assets": False,
        "attribution_in_description": False,
        "guardrail_severity": "none",
    }
    values.update(overrides)
    return ComplianceFacts(**values)  # type: ignore[arg-type]


def _status(report_items: list, code: str) -> CheckStatus:  # type: ignore[type-arg]
    return next(item.status for item in report_items if item.code == code)


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({"music_license": "CC0"}, CheckStatus.OK),
        ({"music_license": ""}, CheckStatus.FAIL),
        ({"music_license": "CC BY-NC", "music_non_commercial": True}, CheckStatus.FAIL),
        (
            {"music_license": "CC BY", "music_attribution_required": True},
            CheckStatus.WARN,
        ),
        (
            {
                "music_license": "CC BY",
                "music_attribution_required": True,
                "music_attribution_in_description": True,
            },
            CheckStatus.OK,
        ),
    ],
)
def test_music_license_table(overrides: dict[str, object], expected: CheckStatus) -> None:
    report = evaluate(_facts(**overrides))
    assert _status(report.items, "music_license") is expected


def test_no_music_means_no_music_item() -> None:
    report = evaluate(_facts())
    assert all(item.code != "music_license" for item in report.items)


def test_similar_script_is_a_warning_and_fresh_script_is_fine() -> None:
    assert (
        _status(evaluate(_facts(similar_to_previous=True)).items, "similar_to_previous")
        is CheckStatus.WARN
    )
    assert _status(evaluate(_facts()).items, "similar_to_previous") is CheckStatus.OK


def test_warnings_do_not_block_publication() -> None:
    report = evaluate(_facts(similar_to_previous=True, stock_only=True, mass_production=True))
    assert report.blocking is False


def test_affiliate_link_without_disclosure_blocks() -> None:
    report = evaluate(_facts(affiliate_link=True, affiliate_disclosed_first=False))
    assert _status(report.items, "affiliate_disclosure") is CheckStatus.FAIL
    assert report.blocking is True


def test_affiliate_link_with_disclosure_passes() -> None:
    report = evaluate(_facts(affiliate_link=True, affiliate_disclosed_first=True))
    assert _status(report.items, "affiliate_disclosure") is CheckStatus.OK

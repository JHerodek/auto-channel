from dataclasses import replace

import pytest

from autochannel.domain.compliance import CheckStatus, ComplianceFacts, evaluate

COMPLETE = ComplianceFacts(
    has_ai_scene=False,
    synthetic_content=False,
    uses_synthetic_voice=True,
    synthetic_reviewed=True,
    kids_answered=True,
    made_for_kids=False,
    niche_requires_disclaimer=True,
    disclaimer_in_description=True,
    has_attribution_assets=True,
    attribution_in_description=True,
    guardrail_severity="none",
    seo_problems=[],
)


def _status(facts: ComplianceFacts, code: str) -> CheckStatus:
    report = evaluate(facts)
    return next(item.status for item in report.items if item.code == code)


def test_complete_and_correct_facts_are_all_ok() -> None:
    report = evaluate(COMPLETE)
    assert report.blocking is False
    assert all(item.status is CheckStatus.OK for item in report.items)


@pytest.mark.parametrize(
    ("changes", "code", "status"),
    [
        (
            {"has_ai_scene": True, "synthetic_content": False},
            "synthetic_disclosure",
            CheckStatus.FAIL,
        ),
        ({"synthetic_reviewed": False}, "synthetic_disclosure", CheckStatus.WARN),
        ({"kids_answered": False}, "made_for_kids", CheckStatus.FAIL),
        (
            {"niche_requires_disclaimer": True, "disclaimer_in_description": False},
            "disclaimer",
            CheckStatus.FAIL,
        ),
        (
            {"has_attribution_assets": True, "attribution_in_description": False},
            "stock_attribution",
            CheckStatus.FAIL,
        ),
        ({"guardrail_severity": "blocking"}, "guardrails", CheckStatus.FAIL),
        ({"guardrail_severity": "warning"}, "guardrails", CheckStatus.WARN),
        ({"seo_problems": ["title_too_long"]}, "seo_limits", CheckStatus.FAIL),
    ],
)
def test_each_fail_or_warn_condition(
    changes: dict[str, object], code: str, status: CheckStatus
) -> None:
    facts = replace(COMPLETE, **changes)  # type: ignore[arg-type]
    assert _status(facts, code) is status


def test_a_fail_blocks_and_a_warn_does_not() -> None:
    assert evaluate(replace(COMPLETE, kids_answered=False)).blocking is True
    assert evaluate(replace(COMPLETE, synthetic_reviewed=False)).blocking is False


def test_ai_scene_with_disclosure_is_ok() -> None:
    facts = replace(COMPLETE, has_ai_scene=True, synthetic_content=True)
    assert _status(facts, "synthetic_disclosure") is CheckStatus.OK

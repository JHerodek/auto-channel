"""Ações permitidas por estado (F1-T26a): a UI só oferece o que a máquina aceita."""

import pytest

from autochannel.domain.production import ProductionStatus as S
from autochannel.domain.production import can_apply


@pytest.mark.parametrize(
    ("event", "status", "allowed"),
    [
        ("approve_script", S.SCRIPT_REVIEW, True),
        ("approve_script", S.REVIEW, False),
        ("export", S.REVIEW, True),
        ("schedule", S.REVIEW, True),
        ("schedule", S.SCRIPT_REVIEW, False),
        ("archive", S.REVIEW, True),
        ("archive", S.PRODUCING, False),
        ("restore", S.ARCHIVED, True),
        ("restore", S.REVIEW, False),
        ("retry", S.FAILED, True),
        ("retry", S.REVIEW, False),
        ("no_such_event", S.REVIEW, False),
    ],
)
def test_can_apply_matches_the_state_machine(event: str, status: S, allowed: bool) -> None:
    assert can_apply(event, status) is allowed

import pytest

from autochannel.repair.report import Status, StepResult, exit_code


def _result(status: Status) -> StepResult:
    return StepResult(step="teste", status=status, message="mensagem de teste")


@pytest.mark.parametrize(
    ("statuses", "expected"),
    [
        ([], 0),
        ([Status.OK], 0),
        ([Status.OK, Status.FIXED], 0),
        ([Status.OK, Status.WARN], 1),
        ([Status.WARN, Status.ATTENTION], 2),
        ([Status.ATTENTION], 2),
    ],
)
def test_exit_code_follows_worst_status(statuses: list[Status], expected: int) -> None:
    assert exit_code([_result(s) for s in statuses]) == expected

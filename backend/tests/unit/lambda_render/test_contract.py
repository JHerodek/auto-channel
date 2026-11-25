import pytest
from contract import ContractError, parse_event


def _raw(**overrides: object) -> dict[str, object]:
    base: dict[str, object] = {
        "job_id": "job-1",
        "args": ["-i", "{input0}", "{output}"],
        "inputs": [{"name": "input0", "url": "https://exemplo.invalid/a.mp4"}],
        "output": {"url": "https://exemplo.invalid/out", "key": "render/p/j/output.mp4"},
        "expect": {"frame_count": 90, "segment_hash": "abcd"},
        "callback": {"url": "https://exemplo.invalid/cb", "secret_param": "/x/y"},
    }
    base.update(overrides)
    return base


def test_valid_event_parses() -> None:
    event = parse_event(_raw())
    assert event.job_id == "job-1"
    assert event.inputs[0].name == "input0"
    assert event.output.key == "render/p/j/output.mp4"
    assert event.expect is not None
    assert event.expect.frame_count == 90


def test_event_without_output_is_a_validation_error() -> None:
    raw = _raw()
    del raw["output"]
    with pytest.raises(ContractError):
        parse_event(raw)


def test_args_must_be_text_list() -> None:
    with pytest.raises(ContractError):
        parse_event(_raw(args="-i"))

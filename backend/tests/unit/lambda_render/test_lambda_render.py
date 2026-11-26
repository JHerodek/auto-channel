import hashlib
import importlib
from pathlib import Path
from typing import Any

import pytest

EVENT: dict[str, Any] = {
    "job_id": "job-1",
    "args": ["-y", "-i", "{input0}", "-vf", "scale=1280:720", "{output}"],
    "inputs": [{"name": "input0", "url": "https://files.test/in0"}],
    "output": {"url": "https://files.test/out", "key": "render/p/j/output.mp4"},
    "expect": {"frame_count": 90, "segment_hash": "digest-1"},
}


def _contract() -> Any:
    return importlib.import_module("contract")


def _handler() -> Any:
    return importlib.import_module("handler")


def test_event_loads_and_missing_output_is_error() -> None:
    contract = _contract()
    event = contract.parse_event(EVENT)
    assert event.expect.frame_count == 90
    broken = {k: v for k, v in EVENT.items() if k != "output"}
    with pytest.raises(contract.EventError):
        contract.parse_event(broken)


def test_validate_reexports_argcheck_rules() -> None:
    validate = importlib.import_module("validate")
    with pytest.raises(ValueError, match=r"não permitido|refused|recusad|protocolo|opção|filtro"):
        validate.validate_ffmpeg_args(["-i", "http://evil/x", "{output}"], ["input0"])
    validate.validate_ffmpeg_args(EVENT["args"], ["input0"])


def _fakes(output_bytes: bytes = b"mp4" * 10, frames: int = 90) -> dict[str, Any]:
    calls: dict[str, Any] = {"uploads": []}

    def downloader(url: str, dest: Path) -> None:
        dest.write_bytes(b"clip")

    def runner(args: list[str]) -> None:
        output = Path(args[-1])
        output.write_bytes(output_bytes)
        calls["args"] = args

    def counter(path: Path) -> int:
        return frames

    def uploader(url: str, src: Path) -> None:
        calls["uploads"].append((url, src.read_bytes()))

    return {"downloader": downloader, "runner": runner, "counter": counter,
            "uploader": uploader, "calls": calls}  # fmt: skip


def test_happy_path_returns_ok_with_hash_and_cleans_workdir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    handler_mod = _handler()
    fakes = _fakes()
    created: list[Path] = []
    real_mkdtemp = handler_mod.tempfile.mkdtemp

    def spy(**kwargs: Any) -> str:
        path = real_mkdtemp(**kwargs)
        created.append(Path(path))
        return path

    monkeypatch.setattr(handler_mod.tempfile, "mkdtemp", spy)
    result = handler_mod.handler(
        EVENT,
        None,
        downloader=fakes["downloader"],
        uploader=fakes["uploader"],
        runner=fakes["runner"],
        counter=fakes["counter"],
    )
    assert result["status"] == "ok"
    assert result["frame_count"] == 90
    assert result["sha256"] == hashlib.sha256(b"mp4" * 10).hexdigest()
    assert fakes["calls"]["uploads"][0][0] == "https://files.test/out"
    assert all(not path.exists() for path in created)


def test_frame_mismatch_is_error(monkeypatch: pytest.MonkeyPatch) -> None:
    handler_mod = _handler()
    fakes = _fakes(frames=89)
    result = handler_mod.handler(
        EVENT, None, downloader=fakes["downloader"], uploader=fakes["uploader"],
        runner=fakes["runner"], counter=fakes["counter"],
    )  # fmt: skip
    assert result["status"] == "error"
    assert result["code"] == "render.frame_mismatch"
    assert fakes["calls"]["uploads"] == []


def test_refused_argument_runs_nothing() -> None:
    handler_mod = _handler()
    evil = {**EVENT, "args": ["-i", "pipe:1", "{output}"]}
    called: list[Any] = []
    result = handler_mod.handler(evil, None, runner=lambda a: called.append(a))
    assert result["code"] == "agent.args_refused"
    assert called == []

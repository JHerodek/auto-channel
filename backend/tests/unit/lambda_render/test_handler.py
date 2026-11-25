import hashlib
from pathlib import Path
from typing import Any

import handler as lambda_handler
import pytest
from argcheck import ArgCheckError
from handler import RenderError, handler

REPO = Path(__file__).resolve().parents[4]
FFMPEG = REPO / "tools" / "ffmpeg" / "bin" / "ffmpeg"
FFPROBE = REPO / "tools" / "ffmpeg" / "bin" / "ffprobe"


def _event(frame_count: int | None = 90, args: list[str] | None = None) -> dict[str, Any]:
    return {
        "job_id": "job-1",
        "args": args or ["-i", "{input0}", "-frames:v", "90", "{output}"],
        "inputs": [{"name": "input0", "url": "https://exemplo.invalid/in.mp4"}],
        "output": {"url": "https://exemplo.invalid/out", "key": "render/p/j/output.mp4"},
        "expect": {"frame_count": frame_count, "segment_hash": None},
    }


def _fakes(tmp_path: Path, *, frames: int = 90, size: int = 16) -> dict[str, Any]:
    calls: dict[str, Any] = {"uploaded": None, "argv": None}

    def downloader(url: str, dest: Path, max_bytes: int) -> None:
        dest.write_bytes(b"entrada")

    def runner(argv: list[str]) -> None:
        calls["argv"] = argv
        out = Path(argv[-1])
        out.write_bytes(b"x" * size)

    def probe(path: Path) -> int:
        return frames

    def uploader(src: Path, url: str) -> None:
        calls["uploaded"] = (src, url)

    calls.update(downloader=downloader, runner=runner, probe=probe, uploader=uploader)
    return calls


def _run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fakes: dict[str, Any], **kw: Any) -> Any:
    monkeypatch.setattr(lambda_handler, "TMP_DIR", str(tmp_path))
    return handler(
        kw.pop("event", _event()),
        None,
        downloader=fakes["downloader"],
        uploader=fakes["uploader"],
        runner=fakes["runner"],
        probe=fakes["probe"],
        **kw,
    )


def test_happy_path_returns_ok_and_uploads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fakes = _fakes(tmp_path)
    result = _run(tmp_path, monkeypatch, fakes)
    assert result["status"] == "ok"
    assert result["frame_count"] == 90
    assert result["sha256"] == hashlib.sha256(b"x" * 16).hexdigest()
    assert fakes["uploaded"][1] == "https://exemplo.invalid/out"
    assert list(tmp_path.iterdir()) == []  # o diretório de trabalho some também no caminho feliz


def test_frame_mismatch_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(RenderError) as error:
        _run(tmp_path, monkeypatch, _fakes(tmp_path, frames=89))
    assert error.value.code == "render.frame_mismatch"


def test_failure_cleans_the_workdir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fakes = _fakes(tmp_path)

    def failing(argv: list[str]) -> None:
        raise RuntimeError("ffmpeg caiu")

    fakes["runner"] = failing
    with pytest.raises(RuntimeError):
        _run(tmp_path, monkeypatch, fakes)
    assert list(tmp_path.iterdir()) == []


def test_output_over_limit_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(lambda_handler, "MAX_OUTPUT_BYTES", 8)
    with pytest.raises(RenderError) as error:
        _run(tmp_path, monkeypatch, _fakes(tmp_path, size=16))
    assert error.value.code == "render.output_too_large"


def test_invalid_args_are_refused_before_any_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    called: list[str] = []
    fakes = _fakes(tmp_path)
    fakes["downloader"] = lambda url, dest, mx: called.append(url)
    bad = _event(args=["-i", "{input0}", "lavfi=color", "{output}"])
    with pytest.raises(ArgCheckError, match=r"não permitido|placeholder|-i precisa"):
        _run(tmp_path, monkeypatch, fakes, event=bad)
    assert called == []


@pytest.mark.skipif(not FFMPEG.exists(), reason="rode scripts/fetch-ffmpeg antes")
def test_real_ffmpeg_renders_a_short_clip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    monkeypatch.setattr(lambda_handler, "FFMPEG_PATH", str(FFMPEG))
    monkeypatch.setattr(lambda_handler, "FFPROBE_PATH", str(FFPROBE))
    monkeypatch.setattr(lambda_handler, "TMP_DIR", str(tmp_path))
    source = tmp_path / "source.mp4"
    subprocess.run(  # noqa: S603
        [
            str(FFMPEG),
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "testsrc=duration=1:size=320x240:rate=30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(source),
        ],
        check=True,
    )

    def downloader(url: str, dest: Path, max_bytes: int) -> None:
        dest.write_bytes(source.read_bytes())

    uploads: list[Path] = []
    event = _event(
        frame_count=30,
        args=[
            "-i",
            "{input0}",
            "-frames:v",
            "30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "{output}",
        ],
    )
    result = handler(
        event,
        None,
        downloader=downloader,
        uploader=lambda src, url: uploads.append(src),
    )
    assert result["status"] == "ok"
    assert result["frame_count"] == 30
    assert [p.name for p in uploads] == ["output.mp4"]
    assert not uploads[0].exists()  # o diretório de trabalho some ao final


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://exemplo.invalid/x", "data:,x"])
def test_only_http_urls_are_fetched_or_put(tmp_path: Path, url: str) -> None:
    """`urllib` abriria `file:` e `ftp:`; a imagem só aceita HTTP(S)."""
    with pytest.raises(RenderError) as error:
        lambda_handler.http_get(url, tmp_path / "x", 10)
    assert error.value.code == "render.invalid_url"
    with pytest.raises(RenderError) as error:
        lambda_handler.http_put(tmp_path / "x", url)
    assert error.value.code == "render.invalid_url"

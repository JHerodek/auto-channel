import json
import os
from pathlib import Path

import pytest

from autochannel.render.ffmpeg.transitions import build_junction_args
from autochannel.render.profile import RenderProfile

GOLDEN_DIR = Path(__file__).resolve().parents[2] / "golden"


def _check_golden(name: str, args: list[str]) -> None:
    path = GOLDEN_DIR / f"{name}.json"
    if os.environ.get("UPDATE_GOLDEN") == "1" or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(args, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    assert args == json.loads(path.read_text(encoding="utf-8"))


def test_fade_junction_has_exact_frames_and_duration() -> None:
    args = build_junction_args("a.mp4", "b.mp4", "j.mp4", "fade", 16, RenderProfile())
    graph = args[args.index("-filter_complex") + 1]
    assert "xfade=transition=fade:duration=0.533333:offset=0" in graph
    assert args[args.index("-frames:v") + 1] == "16"
    _check_golden("junction_fade_16", args)


def test_wipe_left_junction_golden() -> None:
    args = build_junction_args("a.mp4", "b.mp4", "j.mp4", "wipeleft", 16, RenderProfile())
    _check_golden("junction_wipeleft_16", args)


def test_unknown_transition_is_refused() -> None:
    with pytest.raises(ValueError, match="sem suporte"):
        build_junction_args("a.mp4", "b.mp4", "j.mp4", "spin", 16, RenderProfile())

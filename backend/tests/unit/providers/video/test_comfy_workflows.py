"""Workflows versionados do ComfyUI (F3-T24): marcadores, JSON válido e nomes desconhecidos."""

import json
from typing import Any

import pytest

from autochannel.domain.errors import DomainError
from autochannel.providers.video.comfyui import load_workflow, render_workflow

PARAMS: dict[str, Any] = {
    "prompt": "a lake at dawn",
    "width": 768,
    "height": 512,
    "frames": 121,
    "seed": 42,
}


@pytest.mark.parametrize("name", ["wan22_5b_t2v@v1", "ltx_video_t2v@v1"])
def test_workflow_renders_to_valid_json_with_values(name: str) -> None:
    rendered = render_workflow(load_workflow(name), PARAMS)
    json.dumps(rendered)  # deve ser serializável para a API do ComfyUI
    assert "{{" not in json.dumps(rendered)


def test_ltx_workflow_takes_prompt_size_frames_and_seed() -> None:
    rendered = render_workflow(load_workflow("ltx_video_t2v@v1"), PARAMS)
    assert rendered["2"]["inputs"]["text"] == "a lake at dawn"
    assert rendered["5"]["inputs"]["width"] == 768
    assert rendered["5"]["inputs"]["height"] == 512
    assert rendered["5"]["inputs"]["length"] == 121
    assert rendered["6"]["inputs"]["seed"] == 42


def test_ltx_workflow_missing_marker_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        render_workflow(load_workflow("ltx_video_t2v@v1"), {"prompt": "x"})
    assert error.value.code == "comfy.missing_param"


def test_unknown_workflow_is_refused() -> None:
    with pytest.raises(DomainError) as error:
        load_workflow("inexistente@v9")
    assert error.value.code == "comfy.unknown_workflow"

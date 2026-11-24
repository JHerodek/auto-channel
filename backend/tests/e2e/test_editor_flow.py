"""Fluxo do editor (F3-T21, passo 4): editar, desfazer, renderizar trecho e comparar com o final.

Pela API, como a UI faz: dividir, aparar, texto e transição; depois desfazer tudo. Com o
documento de volta ao original, o trecho renderizado tem de bater com os mesmos quadros do
render final (PSNR quadro a quadro >= 40 dB, tolerância visual aprovada). O FFmpeg é o fixado.
"""

import asyncio
import re
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from autochannel.render.ffmpeg.run import ffprobe_json, run_checked
from autochannel.render.ffmpeg.segment import count_frames
from tests.e2e.conftest import wait_for
from tests.e2e.fakes import ScriptedLLM
from tests.e2e.flow import FRAME_S, create_project, produce_to_review

RANGE_START = 30
RANGE_FRAMES = 60  # 2 s a 30 fps
MIN_PSNR_DB = 40.0


def _apply(client: TestClient, timeline: str, version: int, op: dict[str, Any]) -> dict[str, Any]:
    response = client.post(f"{timeline}/ops", json={"base_version": version, "op": op})
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def _download(client: TestClient, url: str, target: Path) -> Path:
    response = client.get(url)
    assert response.status_code == 200, response.text
    target.write_bytes(response.content)
    return target


async def _psnr_mean(
    final: Path, preview: Path, start: int, frames: int, stats: Path
) -> list[float]:
    """PSNR quadro a quadro: frames [start, start+frames) do final contra o trecho inteiro."""
    await run_checked(
        [
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(final),
            "-i",
            str(preview),
            "-filter_complex",
            f"[0:v]trim=start_frame={start}:end_frame={start + frames},setpts=PTS-STARTPTS[a];"
            f"[1:v]setpts=PTS-STARTPTS[b];[a][b]psnr=stats_file={stats}",
            "-f",
            "null",
            "-",
        ],
        timeout_s=900,
    )
    text = await asyncio.to_thread(stats.read_text, encoding="utf-8")
    return [float(m) for m in re.findall(r"psnr_avg:([0-9.]+)", text)]


async def test_edits_undo_and_range_preview_matches_the_final_render(
    e2e_client: TestClient, fake_providers: ScriptedLLM, tmp_path: Path
) -> None:
    client = e2e_client
    projects = create_project(client)
    base = produce_to_review(client, projects)
    timeline = f"{base}/timeline"

    fetched = client.get(timeline)
    assert fetched.status_code == 200, fetched.text
    original = fetched.json()
    original_clips = [(c["id"], c["frame_count"]) for c in original["document"]["clips"]]
    total = sum(count for _, count in original_clips)
    assert total >= RANGE_START + RANGE_FRAMES, f"timeline curta demais: {total} quadros"
    version = original["version"]

    # 1) dividir o primeiro clipe ao meio
    first_id, first_count = original_clips[0]
    split_at = original["document"]["clips"][0]["start_frame"] + first_count // 2
    doc = _apply(
        client,
        timeline,
        version,
        {"op": "split", "clip": first_id, "at_frame": split_at},
    )
    version = doc["version"]
    assert len(doc["document"]["clips"]) == len(original_clips) + 1

    # 2) transição entre o segundo e o terceiro clipe (nos ids novos)
    ids = [c["id"] for c in doc["document"]["clips"]]
    doc = _apply(
        client,
        timeline,
        version,
        {
            "op": "set_transition",
            "from_clip": ids[1],
            "to_clip": ids[2],
            "kind": "fade",
            "frame_count": 16,
        },
    )
    version = doc["version"]
    assert len(doc["document"]["transitions"]) == 1

    # 3) aparar 10 quadros do fim do último clipe
    doc = _apply(
        client,
        timeline,
        version,
        {"op": "trim", "clip": ids[-1], "edge": "end", "delta": -10},
    )
    version = doc["version"]
    assert doc["document"]["clips"][-1]["frame_count"] == original_clips[-1][1] - 10

    # 4) texto sobre os primeiros 30 quadros
    doc = _apply(
        client,
        timeline,
        version,
        {
            "op": "add_text",
            "start_frame": 0,
            "frame_count": 30,
            "text": "Teste",
            "preset": "title",
        },
    )
    version = doc["version"]
    assert len(doc["document"]["texts"]) == 1

    # desfazer tudo: 4 edições voltam ao documento original
    for _ in range(4):
        undone = client.post(f"{timeline}/actions/undo", json={"base_version": version})
        assert undone.status_code == 200, undone.text
        version = undone.json()["version"]
    restored = undone.json()["document"]
    assert [(c["id"], c["frame_count"]) for c in restored["clips"]] == original_clips
    assert restored["texts"] == []
    assert restored["transitions"] == []

    # 5) trecho de 2 s do documento original; o worker monta a prévia pelos mesmos jobs
    rng = {"start_frame": RANGE_START, "end_frame": RANGE_START + RANGE_FRAMES}
    queued = client.post(f"{timeline}/actions/render-range", json=rng)
    assert queued.status_code == 202, queued.text

    def range_done() -> dict[str, Any] | None:
        body = client.get(f"{timeline}/range-render").json()
        if body["status"] == "failed":
            raise AssertionError(f"render do trecho falhou: {body}")
        return body if body["status"] == "done" and body["asset_id"] else None

    preview_body = wait_for(range_done, timeout=600)
    project_id = re.search(r"/projects/([^/]+)", projects).group(1)  # type: ignore[union-attr]
    preview_url = f"/api/v1/projects/{project_id}/assets/{preview_body['asset_id']}/content"
    preview = _download(client, preview_url, tmp_path / "preview.mp4")

    # 6) render final da mesma edição original
    final_body = client.get(f"{base}/render").json()
    assert final_body["status"] == "done", final_body
    final = _download(client, final_body["output_url"], tmp_path / "final.mp4")

    # o trecho tem os quadros pedidos e o áudio bate com o vídeo (±1 quadro)
    assert await count_frames(preview) == RANGE_FRAMES
    probe = await ffprobe_json(preview)
    audio_s = float(next(s for s in probe["streams"] if s["codec_type"] == "audio")["duration"])
    assert abs(audio_s - RANGE_FRAMES / 30) <= FRAME_S + 0.001

    # a prévia é fiel ao final: quadro a quadro, no mesmo intervalo
    values = await _psnr_mean(final, preview, RANGE_START, RANGE_FRAMES, tmp_path / "psnr.log")
    assert len(values) == RANGE_FRAMES, f"esperava {RANGE_FRAMES} quadros, veio {len(values)}"
    assert sum(values) / len(values) >= MIN_PSNR_DB

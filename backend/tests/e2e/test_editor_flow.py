"""Fluxo do editor (F3-T21, ADR-019): editar, renderizar a versão editada e conferir o trecho.

Pela API, como a UI faz: dividir, mover, aparar, texto e transição. Depois "Renderizar versão
editada": o áudio mestre é remontado a partir dos clipes e o MP4 final sai do rascunho, com
vídeo = áudio (±1 quadro) e exatamente os quadros da timeline editada. O trecho renderizado
tem de bater com os mesmos quadros desse final COM as edições (PSNR quadro a quadro >= 40 dB).
Por fim, exportar (que publica o render mais recente) é aceito. O FFmpeg é o fixado.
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
from tests.e2e.flow import (
    FRAME_S,
    answer_compliance,
    create_project,
    produce_to_review,
    stream_durations,
)

RANGE_FRAMES = 60  # 2 s a 30 fps
TRANSITION_FRAMES = 16
MIN_PSNR_DB = 40.0
IDENTICAL_PSNR_DB = 100.0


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
            "-reinit_filter",
            "0",
            "-i",
            str(final),
            "-reinit_filter",
            "0",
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
    # quadro idêntico sai como `inf`: conta como o teto, não some da lista
    return [min(float(m), IDENTICAL_PSNR_DB) for m in re.findall(r"psnr_avg:(\S+)", text)]


def _edit(client: TestClient, timeline: str) -> dict[str, Any]:
    """Dividir, mover, aparar, texto e transição. Devolve o rascunho editado."""
    original = client.get(timeline).json()
    clips = original["document"]["clips"]
    assert len(clips) >= 3, "o fluxo precisa de pelo menos 3 cenas"
    version = original["version"]

    # 1) dividir o primeiro clipe ao meio: a 2ª metade continua a cena (legendas e narração)
    first = clips[0]
    doc = _apply(
        client,
        timeline,
        version,
        {"op": "split", "clip": first["id"], "at_frame": first["frame_count"] // 2},
    )
    version = doc["version"]
    assert doc["document"]["clips"][1]["scene_offset"] == first["frame_count"] // 2

    # 2) mover o último clipe para a 2ª posição: a narração tem de ser reordenada junto
    last_id = doc["document"]["clips"][-1]["id"]
    doc = _apply(client, timeline, version, {"op": "move", "clip": last_id, "to_index": 1})
    version = doc["version"]
    assert doc["document"]["clips"][1]["id"] == last_id

    # 3) aparar 10 quadros do fim do último clipe: a duração total muda
    tail = doc["document"]["clips"][-1]
    doc = _apply(
        client,
        timeline,
        version,
        {"op": "trim", "clip": tail["id"], "edge": "end", "delta": -10},
    )
    version = doc["version"]

    # 4) texto sobre os primeiros 30 quadros
    doc = _apply(
        client,
        timeline,
        version,
        {"op": "add_text", "start_frame": 0, "frame_count": 30, "text": "Teste", "preset": "title"},
    )
    version = doc["version"]

    # 5) transição entre os dois últimos clipes
    ids = [c["id"] for c in doc["document"]["clips"]]
    doc = _apply(
        client,
        timeline,
        version,
        {
            "op": "set_transition",
            "from_clip": ids[-2],
            "to_clip": ids[-1],
            "kind": "fade",
            "frame_count": TRANSITION_FRAMES,
        },
    )
    original_total = sum(c["frame_count"] for c in clips)
    assert sum(c["frame_count"] for c in doc["document"]["clips"]) == original_total - 10
    return doc


async def test_edited_final_render_follows_the_edits_and_the_range_matches_it(
    e2e_client: TestClient, fake_providers: ScriptedLLM, tmp_path: Path
) -> None:
    client = e2e_client
    projects = create_project(client)
    base = produce_to_review(client, projects)
    timeline = f"{base}/timeline"
    project_id = re.search(r"/projects/([^/]+)", projects).group(1)  # type: ignore[union-attr]
    before = client.get(f"{base}/render").json()
    assert before["status"] == "done", before

    doc = _edit(client, timeline)
    document = doc["document"]
    total = sum(c["frame_count"] for c in document["clips"])

    # publicar antes de renderizar a versão editada publicaria o vídeo sem as edições
    answer_compliance(client, base)
    refused = client.post(f"{base}/actions/export")
    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "timeline.edited_render_pending"

    # "Renderizar versão editada": o áudio é remontado e o final sai do rascunho
    queued = client.post(f"{timeline}/actions/render", json={"base_version": doc["version"]})
    assert queued.status_code == 202, queued.text

    def edited_final() -> dict[str, Any] | None:
        body = client.get(f"{base}/render").json()
        if body["status"] == "failed":
            raise AssertionError(f"render final falhou: {body}")
        newer = body["version"] > before["version"]
        return body if newer and body["status"] == "done" and body["output_url"] else None

    final_body = wait_for(edited_final, timeout=900)
    final = _download(client, final_body["output_url"], tmp_path / "final.mp4")

    # o final tem exatamente os quadros editados, e o áudio mestre acompanhou (±1 quadro)
    assert await count_frames(final) == total
    video_s, audio_s = stream_durations(final)
    assert abs(video_s - audio_s) <= FRAME_S + 0.001
    assert abs(audio_s - total / 30) <= FRAME_S + 0.001

    # trecho de 2 s antes da junção (a transição fica fora do intervalo e da margem dela)
    boundary = sum(c["frame_count"] for c in document["clips"][:-1])
    start = max(0, boundary - 2 * TRANSITION_FRAMES - RANGE_FRAMES - 1)
    assert start + RANGE_FRAMES <= boundary - 2 * TRANSITION_FRAMES
    rng = {"start_frame": start, "end_frame": start + RANGE_FRAMES}
    queued_range = client.post(f"{timeline}/actions/render-range", json=rng)
    assert queued_range.status_code == 202, queued_range.text

    def range_done() -> dict[str, Any] | None:
        body = client.get(f"{timeline}/range-render").json()
        if body["status"] == "failed":
            raise AssertionError(f"render do trecho falhou: {body}")
        return body if body["status"] == "done" and body["asset_id"] else None

    preview_body = wait_for(range_done, timeout=600)
    preview_url = f"/api/v1/projects/{project_id}/assets/{preview_body['asset_id']}/content"
    preview = _download(client, preview_url, tmp_path / "preview.mp4")

    # o trecho tem os quadros pedidos e o áudio bate com o vídeo (±1 quadro)
    assert await count_frames(preview) == RANGE_FRAMES
    probe = await ffprobe_json(preview)
    preview_audio = float(
        next(s for s in probe["streams"] if s["codec_type"] == "audio")["duration"]
    )
    assert abs(preview_audio - RANGE_FRAMES / 30) <= FRAME_S + 0.001

    # a prévia é fiel ao final editado: quadro a quadro, no mesmo intervalo
    values = await _psnr_mean(final, preview, start, RANGE_FRAMES, tmp_path / "psnr.log")
    assert len(values) == RANGE_FRAMES, f"esperava {RANGE_FRAMES} quadros, veio {len(values)}"
    assert sum(values) / len(values) >= MIN_PSNR_DB

    # com a versão editada renderizada, exportar é aceito (e publica esse render)
    exported = client.post(f"{base}/actions/export")
    assert exported.status_code == 200, exported.text

"""Caminho feliz (F1-T29, passo 2): ideia → roteiro → render → REVIEW → exportação, pela API.

Usa só os endpoints que a UI usa. Os provedores são fakes; o FFmpeg é o fixado (ffmpeg.lock).
"""

from pathlib import Path

from fastapi.testclient import TestClient

from tests.e2e.conftest import wait_for
from tests.e2e.fakes import ScriptedLLM
from tests.e2e.flow import (
    FRAME_S,
    answer_compliance,
    create_project,
    package_ready,
    produce_to_review,
    stream_durations,
)


def test_idea_to_export_with_fakes(e2e_client: TestClient, fake_providers: ScriptedLLM) -> None:
    client = e2e_client
    projects = create_project(client)
    base = produce_to_review(client, projects)

    answer_compliance(client, base)
    exported = client.post(f"{base}/actions/export")
    assert exported.status_code == 200, exported.text
    assert exported.json()["status"] == "EXPORTED"

    package = package_ready(client, base)
    folder = Path(package["path"])
    assert package["files"] == ["video.mp4", "thumbnail.jpg", "metadados.txt"]
    assert (folder / "metadados.txt").read_text(encoding="utf-8").startswith("TÍTULO")

    # Duração: vídeo e áudio do MP4 batem (±1 quadro) e são a duração do render (soma das
    # cenas, medida no áudio real da narração; o alvo do roteiro é só referência).
    rendered_s = client.get(f"{base}/render").json()["duration_s"]
    video_s, audio_s = stream_durations(folder / "video.mp4")
    assert rendered_s > 0
    assert abs(video_s - rendered_s) <= FRAME_S + 0.001, (video_s, rendered_s)
    assert abs(video_s - audio_s) <= FRAME_S + 0.001, (video_s, audio_s)
    assert fake_providers.schemas  # o LLM foi chamado pelo pipeline
    assert client.get(f"{base}").json()["status"] == "EXPORTED"
    assert wait_for(lambda: folder.is_dir() or None, timeout=5)

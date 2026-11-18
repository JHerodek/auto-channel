"""Passos do E2E que se repetem: criar o projeto com fakes e levar a produção até REVIEW."""

import json
import subprocess
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from autochannel.render.ffmpeg.binaries import ffprobe_path
from tests.e2e.conftest import wait_for

PROJECT = {"name": "Canal de sono (E2E)", "slug": "canal-sono-e2e"}
COMPLIANCE_ANSWERS = {
    "synthetic_content": False,
    "synthetic_reviewed": True,
    "made_for_kids": False,
    "kids_reviewed": True,
}
FRAME_S = 1 / 30


def stream_durations(path: Path) -> tuple[float, float]:
    """Duração (s) dos fluxos de vídeo e de áudio, pelo ffprobe fixado (ffmpeg.lock)."""
    # Binário fixado pelo projeto e caminho local: nenhuma entrada externa.
    out = subprocess.run(  # noqa: S603
        [
            str(ffprobe_path()),
            "-v",
            "error",
            "-show_entries",
            "stream=codec_type,duration",
            "-of",
            "json",
            str(path),
        ],
        capture_output=True,
        check=True,
        timeout=60,
    )
    durations = {
        stream["codec_type"]: float(stream["duration"])
        for stream in json.loads(out.stdout)["streams"]
    }
    return durations["video"], durations["audio"]


def job_done(client: TestClient, job_id: str) -> None:
    def finished() -> bool | None:
        body = client.get(f"/api/v1/jobs/{job_id}").json()
        if body["status"] in {"failed", "dead"}:
            raise AssertionError(
                f"job {body['type']} terminou em {body['status']}: {body['error']}"
            )
        return True if body["status"] == "succeeded" else None

    wait_for(finished, timeout=180)


def jobs_summary(client: TestClient) -> str:
    """Tipo e estado de cada job; os que falharam trazem o código e a mensagem do erro."""
    items = client.get("/api/v1/jobs?limit=200").json()["items"]
    parts = []
    for job in items:
        text = f"{job['type']}={job['status']}"
        if job["status"] in {"failed", "dead"}:
            text += f" ({job.get('error')})"
        parts.append(text)
    return "; ".join(parts)


def create_project(client: TestClient) -> str:
    """Projeto com provedores fake, voz padrão e nenhum segredo real. Devolve a URL-base."""
    pid = client.post("/api/v1/projects", json=PROJECT).json()["id"]
    projects = f"/api/v1/projects/{pid}"
    client.put(f"{projects}/settings/ai", json={"provider": "fake"})
    client.put(f"{projects}/settings/voice", json={"provider": "fake", "aligner": "fake"})
    voice = client.post(
        f"{projects}/voice-profiles",
        json={
            "name": "Voz de teste",
            "provider": "fake",
            "voice_id": "fake-pt",
            "is_default": True,
        },
    )
    assert voice.status_code == 201, voice.text
    return projects


def produce_to_review(client: TestClient, projects: str) -> str:
    """Ideia → roteiro aprovado → fila até REVIEW. Devolve a URL da produção."""
    generated = client.post(f"{projects}/ideas/actions/generate", json={"count": 1})
    assert generated.status_code == 202, generated.text
    job_done(client, generated.json()["job_id"])
    idea = client.get(f"{projects}/ideas").json()["items"][0]
    approved = client.post(f"{projects}/ideas/{idea['id']}/actions/approve")
    assert approved.status_code == 200, approved.text
    productions = f"{projects}/productions"
    base = f"{productions}/{client.get(productions).json()['items'][0]['id']}"

    def script_reviewable() -> bool | None:
        script = client.get(f"{base}/script")
        return True if script.status_code == 200 and script.json()["guardrail_report"] else None

    wait_for(script_reviewable, timeout=180)
    assert client.post(f"{base}/actions/approve-script").status_code == 200

    def review() -> bool | None:
        return True if client.get(base).json()["status"] == "REVIEW" else None

    try:
        wait_for(review, timeout=420)
    except AssertionError as error:
        raise AssertionError(f"{error}; jobs: {jobs_summary(client)}") from error
    # SEO e thumbnails saem da fila depois do render; a conformidade e a publicação precisam deles
    wait_for(lambda: client.get(f"{base}/seo").status_code == 200 or None, timeout=180)
    wait_for(lambda: client.get(f"{base}/thumbnails").json() or None, timeout=180)
    return base


def answer_compliance(client: TestClient, base: str) -> None:
    answered = client.put(f"{base}/compliance/answers", json=COMPLIANCE_ANSWERS)
    assert answered.status_code == 200, answered.text


def package_ready(client: TestClient, base: str) -> dict[str, Any]:
    def ready() -> dict[str, Any] | None:
        response = client.get(f"{base}/export")
        return response.json() if response.status_code == 200 else None

    return wait_for(ready, timeout=120)

"""GET /system/hardware (F2-T03): 202 na primeira chamada, 200 com o último resultado depois."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import create_engine as create_sync_engine
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from autochannel.db.models.job import Job

URL = "/api/v1/system/hardware"
RESULT: dict[str, Any] = {
    "encoders": {"libx264": True, "h264_nvenc": False, "h264_qsv": True, "h264_amf": False}
}


def _jobs(tmp_path: Path) -> list[Job]:
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session:
        return list(session.scalars(select(Job).where(Job.type == "system.hardware")))


def _finish(tmp_path: Path, result: dict[str, Any], *, status: str = "succeeded") -> None:
    factory = sessionmaker(create_sync_engine(f"sqlite:///{tmp_path / 'api.db'}"))
    with factory() as session:
        job = session.scalars(select(Job).where(Job.type == "system.hardware")).first()
        assert job is not None
        job.status = status
        job.result = result
        job.finished_at = datetime.now(UTC)
        session.commit()


def test_first_call_queues_the_job_and_answers_202(api_client: TestClient, tmp_path: Path) -> None:
    response = api_client.get(URL)

    assert response.status_code == 202, response.text
    jobs = _jobs(tmp_path)
    assert len(jobs) == 1
    assert response.json() == {"job_id": str(jobs[0].id)}
    assert jobs[0].project_id is None  # é da máquina, não de um canal


def test_a_second_call_while_it_runs_does_not_queue_another_job(
    api_client: TestClient, tmp_path: Path
) -> None:
    first = api_client.get(URL)
    second = api_client.get(URL)

    assert second.status_code == 202
    assert second.json() == first.json()
    assert len(_jobs(tmp_path)) == 1


def test_after_the_job_succeeds_the_last_result_is_returned(
    api_client: TestClient, tmp_path: Path
) -> None:
    api_client.get(URL)
    _finish(tmp_path, RESULT)

    response = api_client.get(URL)

    assert response.status_code == 200
    assert response.json()["encoders"] == RESULT["encoders"]
    assert len(_jobs(tmp_path)) == 1  # sem trabalho novo


def test_refresh_runs_the_detection_again(api_client: TestClient, tmp_path: Path) -> None:
    api_client.get(URL)
    _finish(tmp_path, RESULT)

    response = api_client.get(URL, params={"refresh": "true"})

    assert response.status_code == 202
    assert len(_jobs(tmp_path)) == 2


def test_a_failed_job_does_not_count_as_a_result(api_client: TestClient, tmp_path: Path) -> None:
    api_client.get(URL)
    _finish(tmp_path, {}, status="failed")

    response = api_client.get(URL)

    assert response.status_code == 202

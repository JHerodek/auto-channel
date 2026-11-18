import uuid
from datetime import UTC, datetime

from autochannel.api.v1.jobs import _job_out
from autochannel.db.models.job import Job

NOW = datetime(2026, 11, 18, 12, 0, tzinfo=UTC)


def _job(payload: dict[str, object]) -> Job:
    return Job(
        id=uuid.uuid4(),
        type="script.generate",
        status="queued",
        priority=100,
        attempts=0,
        max_attempts=3,
        required_capability="io",
        payload=payload,
        progress=None,
        run_after=NOW,
        created_at=NOW,
    )


def test_production_id_comes_from_the_payload() -> None:
    production = str(uuid.uuid4())
    assert _job_out(_job({"production_id": production})).production_id == production


def test_jobs_without_production_have_null() -> None:
    assert _job_out(_job({"project_id": "x"})).production_id is None

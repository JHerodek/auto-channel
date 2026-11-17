from typing import Annotated, Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from autochannel import __version__
from autochannel.api.deps import SessionDep
from autochannel.db.base import utcnow
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.ratelimit import LIMITS, Limits

router = APIRouter(prefix="/system", tags=["system"])

TEST_RATE_KEY = "test:demo"


class VersionOut(BaseModel):
    version: str


class TestJobIn(BaseModel):
    count: Annotated[int, Field(ge=1, le=50)] = 3
    seconds: Annotated[float, Field(ge=0, le=60)] = 2


class TestJobsOut(BaseModel):
    job_ids: list[str]


@router.get("/version", response_model=VersionOut)
async def get_version() -> VersionOut:
    return VersionOut(version=__version__)


@router.post("/test-job", status_code=202, response_model=TestJobsOut)
async def create_test_jobs(body: TestJobIn, request: Request, session: SessionDep) -> Any:
    """Jogo de demonstração da F0 (só no perfil dev; no resto, a rota não existe)."""
    if request.app.state.deploy_profile != "dev":
        raise DomainError(code="system.not_found", title="Não encontrado", status=404)
    LIMITS.setdefault("test", Limits(rpm=2))  # demonstra o rate limit com 2 por minuto
    job_ids: list[str] = []
    for _ in range(body.count):
        job = await enqueue(
            session,
            "test.sleep",
            {"seconds": body.seconds},
            now=utcnow(),
            rate_key=TEST_RATE_KEY,
        )
        job_ids.append(str(job.id))
    return TestJobsOut(job_ids=job_ids)

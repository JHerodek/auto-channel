from typing import Annotated, Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from autochannel import __version__
from autochannel.api.deps import SessionDep
from autochannel.db.base import utcnow
from autochannel.db.models.credential import Credential
from autochannel.db.models.job import Job
from autochannel.db.models.project import Project
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.ratelimit import LIMITS, Limits
from autochannel.secrets.errors import SecretsError
from autochannel.secrets.service import needs_reconnect

router = APIRouter(prefix="/system", tags=["system"])

TEST_RATE_KEY = "test:demo"


class VersionOut(BaseModel):
    version: str


class TestJobIn(BaseModel):
    count: Annotated[int, Field(ge=1, le=50)] = 3
    seconds: Annotated[float, Field(ge=0, le=60)] = 2


class TestJobsOut(BaseModel):
    job_ids: list[str]


class HardwareOut(BaseModel):
    encoders: dict[
        str, bool
    ]  # encoder -> a máquina o usa (o de hardware passou no encode de teste)
    ffmpeg_version: str | None = None


class OnboardingOut(BaseModel):
    vault_ready: bool  # falso: APP_MASTER_KEY ausente ou inválida, o cofre não grava chaves
    has_gemini_key: bool
    project_count: int
    completed: bool


@router.get("/version", response_model=VersionOut)
async def get_version() -> VersionOut:
    return VersionOut(version=__version__)


def _vault_ready(request: Request) -> bool:
    try:
        request.app.state.kek.get(1)
    except SecretsError:
        return False
    return True


class StatusOut(BaseModel):
    credentials_need_reconnect: bool


@router.get("/status", response_model=StatusOut)
async def get_status(session: SessionDep) -> StatusOut:
    """Avisos de estado do app (F2-T14): credenciais que precisam ser conectadas de novo."""
    return StatusOut(credentials_need_reconnect=await needs_reconnect(session))


@router.get("/onboarding", response_model=OnboardingOut)
async def get_onboarding(session: SessionDep, request: Request) -> OnboardingOut:
    """Assistente de primeiro uso: concluído com chave do Gemini e ao menos um projeto."""
    has_key = (
        await session.execute(
            select(func.count())
            .select_from(Credential)
            .where(
                Credential.scope_type == "global",
                Credential.provider == "gemini",
            )
        )
    ).scalar_one() > 0
    project_count = int(
        (await session.execute(select(func.count()).select_from(Project))).scalar_one()
    )
    return OnboardingOut(
        vault_ready=_vault_ready(request),
        has_gemini_key=has_key,
        project_count=project_count,
        completed=has_key and project_count > 0,
    )


HARDWARE_JOB = "system.hardware"


@router.get(
    "/hardware",
    response_model=HardwareOut,
    responses={202: {"description": "Detecção em andamento; consulte de novo ou acompanhe o job."}},
)
async def get_hardware(session: SessionDep, refresh: bool = False) -> Any:
    """Encoders de vídeo que a máquina usa. A detecção é um job; aqui sai o último resultado.

    Sem resultado ainda (ou com `?refresh=true`), enfileira a detecção e responde 202. Uma
    detecção em andamento é reaproveitada em vez de enfileirar outra.
    """
    if not refresh:
        last = await session.scalar(
            select(Job)
            .where(Job.type == HARDWARE_JOB, Job.status == "succeeded", Job.result.is_not(None))
            .order_by(Job.finished_at.desc())
            .limit(1)
        )
        if last is not None and last.result:
            return HardwareOut(**last.result)
    running = await session.scalar(
        select(Job)
        .where(Job.type == HARDWARE_JOB, Job.status.in_(("queued", "leased")))
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    job = running or await enqueue(session, HARDWARE_JOB, {}, now=utcnow())
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


@router.post("/shutdown", status_code=202)
async def shutdown(request: Request) -> dict[str, str]:
    """Encerra a instância com segurança: o lifespan para o worker antes de sair."""
    request.app.state.shutdown.request_shutdown()
    return {"status": "shutting_down"}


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

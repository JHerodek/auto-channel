from typing import Annotated, Any

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from autochannel import __version__
from autochannel.api.deps import SessionDep
from autochannel.audit.service import audit_request
from autochannel.config import data_paths, get_settings
from autochannel.db.base import utcnow
from autochannel.db.models.credential import Credential
from autochannel.db.models.job import Job
from autochannel.db.models.production import Production
from autochannel.db.models.project import Project
from autochannel.domain.errors import DomainError
from autochannel.jobs.queue import enqueue
from autochannel.jobs.ratelimit import LIMITS, Limits
from autochannel.jobs.types import Capability
from autochannel.repair.diagnostics import DIAGNOSTICS_JOB, ffmpeg_versions
from autochannel.secrets.errors import SecretsError
from autochannel.secrets.service import needs_reconnect
from autochannel.settings.registry import Scope
from autochannel.settings.schemas import RenderSettings, VideoSettings
from autochannel.settings.service import SettingsService
from autochannel.system.benchmark import BENCHMARK_JOB, BenchResult, recommend_profile
from autochannel.system.diagnostic_bundle import build_bundle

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
    # dev | desktop | hybrid. A UI mostra a aba de agentes só no hybrid (F6-T01b).
    deploy_profile: str


@router.get("/status", response_model=StatusOut)
async def get_status(request: Request, session: SessionDep) -> StatusOut:
    """Avisos de estado do app (F2-T14): credenciais que precisam ser conectadas de novo."""
    return StatusOut(
        credentials_need_reconnect=await needs_reconnect(session),
        deploy_profile=str(request.app.state.deploy_profile),
    )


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


class BenchmarkRecommendation(BaseModel):
    resolution: str
    preset: str
    slots: int
    encoder: str


class BenchmarkOut(BaseModel):
    realtime_factor: float
    cpu_count: int
    ram_gb: float
    recommendation: BenchmarkRecommendation


async def _hardware_encoders(session: SessionDep) -> set[str]:
    last = await session.scalar(
        select(Job)
        .where(Job.type == HARDWARE_JOB, Job.status == "succeeded", Job.result.is_not(None))
        .order_by(Job.finished_at.desc())
        .limit(1)
    )
    encoders = (last.result or {}).get("encoders", {}) if last is not None else {}
    return {name for name, usable in encoders.items() if usable}


async def _last_benchmark(session: SessionDep) -> Job | None:
    return await session.scalar(
        select(Job)
        .where(Job.type == BENCHMARK_JOB, Job.status == "succeeded", Job.result.is_not(None))
        .order_by(Job.finished_at.desc())
        .limit(1)
    )


@router.get(
    "/benchmark",
    response_model=BenchmarkOut,
    responses={202: {"description": "Medição em andamento; consulte de novo ou acompanhe o job."}},
)
async def get_benchmark(session: SessionDep, refresh: bool = False) -> Any:
    """Último resultado da medição e o perfil sugerido. Sem resultado, enfileira a medição."""
    if not refresh:
        last = await _last_benchmark(session)
        if last is not None and last.result:
            result = BenchResult(
                realtime_factor=float(last.result["realtime_factor"]),
                cpu_count=int(last.result["cpu_count"]),
                ram_gb=float(last.result["ram_gb"]),
            )
            rec = recommend_profile(result, await _hardware_encoders(session))
            return BenchmarkOut(
                realtime_factor=result.realtime_factor,
                cpu_count=result.cpu_count,
                ram_gb=result.ram_gb,
                recommendation=BenchmarkRecommendation(**rec),
            )
    running = await session.scalar(
        select(Job)
        .where(Job.type == BENCHMARK_JOB, Job.status.in_(("queued", "leased")))
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    job = running or await enqueue(
        session,
        BENCHMARK_JOB,
        {},
        now=utcnow(),
        required_capability=Capability.FFMPEG,
    )
    return JSONResponse(status_code=202, content={"job_id": str(job.id)})


# TODO(F2-T18): documentar a sugestão de perfil no manual (Configurações, Render).
@router.post("/benchmark/actions/apply")
async def apply_benchmark(request: Request, session: SessionDep) -> dict[str, Any]:
    """Grava o perfil sugerido nas Configurações globais: `render` e `video` (com auditoria)."""
    last = await _last_benchmark(session)
    if last is None or not last.result:
        raise DomainError(
            code="system.benchmark_missing",
            title="Nenhuma medição para aplicar",
            status=409,
            detail="Meça o computador antes de aplicar a configuração sugerida.",
        )
    result = BenchResult(
        realtime_factor=float(last.result["realtime_factor"]),
        cpu_count=int(last.result["cpu_count"]),
        ram_gb=float(last.result["ram_gb"]),
    )
    rec = recommend_profile(result, await _hardware_encoders(session))
    service = SettingsService(session)
    applied: dict[str, dict[str, Any]] = {}
    for namespace, model, values in (
        ("video", VideoSettings, {"resolution": rec["resolution"]}),
        ("render", RenderSettings, {k: rec[k] for k in ("preset", "slots", "encoder")}),
    ):
        current = await service.get_layer(Scope.GLOBAL, None, namespace) or {}
        model(**{**current, **values})  # valida a combinação antes de gravar
        await service.put_layer(Scope.GLOBAL, None, namespace, {**current, **values})
        applied[namespace] = values
    await audit_request(
        session,
        request,
        action="system.benchmark.apply",
        entity="settings",
        entity_id="render,video",
        after=applied,
    )
    return {"applied": applied}


class DiagnosticStep(BaseModel):
    step: str
    status: str
    message: str


class DiagnosticsOut(BaseModel):
    steps: list[DiagnosticStep]


async def _last_diagnostics(session: SessionDep) -> Job | None:
    return await session.scalar(
        select(Job)
        .where(Job.type == DIAGNOSTICS_JOB, Job.status == "succeeded", Job.result.is_not(None))
        .order_by(Job.finished_at.desc())
        .limit(1)
    )


@router.post("/diagnostics", status_code=202)
async def start_diagnostics(session: SessionDep) -> dict[str, str]:
    """Enfileira o diagnóstico somente leitura (F2-T12). Não corrige nada."""
    running = await session.scalar(
        select(Job)
        .where(Job.type == DIAGNOSTICS_JOB, Job.status.in_(("queued", "leased")))
        .order_by(Job.created_at.desc())
        .limit(1)
    )
    job = running or await enqueue(session, DIAGNOSTICS_JOB, {}, now=utcnow())
    return {"job_id": str(job.id)}


@router.get(
    "/diagnostics",
    response_model=DiagnosticsOut,
    responses={202: {"description": "Diagnóstico em andamento."}},
)
async def get_diagnostics(session: SessionDep) -> Any:
    """Resultado do último diagnóstico concluído."""
    last = await _last_diagnostics(session)
    if last is not None and last.result:
        return DiagnosticsOut(steps=[DiagnosticStep(**step) for step in last.result["steps"]])
    return JSONResponse(status_code=202, content={"status": "pending"})


class BundleOut(BaseModel):
    name: str
    size_bytes: int


def _folder_sizes(paths: Any) -> dict[str, Any]:
    return {"storage": paths.storage, "exports": paths.exports, "cache": paths.cache}


@router.post("/diagnostic-bundle", status_code=201, response_model=BundleOut)
async def create_diagnostic_bundle(session: SessionDep) -> BundleOut:
    """Gera o pacote de diagnóstico sem segredos em Exportações. O destino não vem do cliente."""
    import asyncio
    import platform
    from pathlib import Path

    paths = data_paths(get_settings())
    last = await _last_diagnostics(session)
    steps = list(last.result["steps"]) if last is not None and last.result else []
    project_count = await session.scalar(select(func.count()).select_from(Project)) or 0
    by_status = (
        await session.execute(select(Production.status, func.count()).group_by(Production.status))
    ).all()
    counts: dict[str, Any] = {
        "projetos": int(project_count),
        "producoes_por_estado": {str(status): int(total) for status, total in by_status},
    }
    versions = {
        "app": __version__,
        "python": platform.python_version(),
        "sistema": platform.system(),
        **ffmpeg_versions(),
    }
    now = utcnow()
    home = str(Path.home())
    target = await asyncio.to_thread(
        build_bundle,
        out_dir=paths.exports,
        now=now,
        logs_dir=paths.logs,
        folders=_folder_sizes(paths),
        steps=steps,
        versions=versions,
        counts=counts,
        username=Path.home().name,
        home=home,
    )
    return BundleOut(name=target.name, size_bytes=target.stat().st_size)

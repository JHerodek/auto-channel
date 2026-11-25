"""E/S remota de um `render.segment` (F6-T01b passo 3a e 4; reaproveitado pelo Lambda em F6-T03b).

Os insumos vão para a área de troca `render/<project>/<job>/`, o servidor entrega URLs
pré-assinadas e guarda o esperado em `job.result` até a volta. Na volta, quem conclui confere
chave, sha256 e quadros antes de gravar o segmento. Sem `Request` aqui: o agente e o Lambda usam
exatamente o mesmo código.
"""

import asyncio
import hashlib
import re
import uuid
import weakref
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import structlog
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.models.job import Job
from autochannel.domain.errors import DomainError
from autochannel.jobs.registry import JobContext
from autochannel.pipeline.render_segments import (
    SegmentPlan,
    finalize_segment,
    prepare_segment,
    remote_args,
)
from autochannel.render.ffmpeg.segment import count_frames
from autochannel.storage.transfer import TransferStore, transfer_key

SEGMENT_TYPE: Final = "render.segment"
URL_EXPIRES_S: Final = 900  # validade das URLs entregues ao agente e ao Lambda
OUTPUT_NAME: Final = "output.mp4"
EXPECT_KEY: Final = "expect"  # onde o lease guarda o esperado em `job.result` até a volta
UPLOAD_DIR: Final = "agent-upload"
STAGING_DIR: Final = "agent-staging"
EXTENSION_RE: Final = re.compile(r"^\.[a-z0-9]{1,8}$")
log = structlog.get_logger()


@dataclass(frozen=True)
class SegmentExpect:
    """O que o servidor espera de volta: decidido na entrega, conferido na volta."""

    segment_hash: str
    frame_count: int
    output_key: str
    keys: tuple[str, ...]  # todos os objetos do job, para apagar ao fim

    def to_json(self) -> dict[str, Any]:
        return {
            "segment_hash": self.segment_hash,
            "frame_count": self.frame_count,
            "output_key": self.output_key,
            "keys": list(self.keys),
        }


@dataclass(frozen=True)
class RemoteIO:
    """Insumos já na área de troca, com as URLs e o esperado da volta."""

    args: list[str]
    inputs: list[dict[str, str]]
    output_url: str
    output_key: str
    expect: SegmentExpect


_JOB_LOCKS: "weakref.WeakValueDictionary[uuid.UUID, asyncio.Lock]" = weakref.WeakValueDictionary()


def complete_lock(job_id: uuid.UUID) -> asyncio.Lock:
    """Uma trava por job: dois callbacks ou `complete` concorrentes não ingerem o segmento 2 vezes.

    Vale dentro do processo único. Quem decide é o recheck do estado no banco sob a trava.
    """
    lock = _JOB_LOCKS.get(job_id)
    if lock is None:
        lock = asyncio.Lock()
        _JOB_LOCKS[job_id] = lock
    return lock


def output_mismatch(detail: str) -> DomainError:
    return DomainError(
        code="agent.output_mismatch",
        title="A saída do agente não confere",
        status=422,
        detail=detail,
    )


def expected_of(job: Job) -> SegmentExpect:
    raw = (job.result or {}).get(EXPECT_KEY)
    if not isinstance(raw, dict):
        raise DomainError(
            code="agent.not_prepared",
            title="O job não foi preparado para o agente",
            status=409,
        )
    return SegmentExpect(
        segment_hash=str(raw["segment_hash"]),
        frame_count=int(raw["frame_count"]),
        output_key=str(raw["output_key"]),
        keys=tuple(str(key) for key in raw["keys"]),
    )


async def remember_expect(
    session_factory: async_sessionmaker[AsyncSession],
    job_id: uuid.UUID,
    worker_id: str,
    expect: SegmentExpect,
) -> None:
    async with session_factory() as session:
        await session.execute(
            update(Job)
            .where(Job.id == job_id, Job.lease_owner == worker_id)
            .values(result={EXPECT_KEY: expect.to_json()})
            .execution_options(synchronize_session=False)
        )
        await session.commit()


def _clip_extension(plan: SegmentPlan) -> str:
    suffix = plan.clip_path.suffix.lower()
    return suffix if EXTENSION_RE.match(suffix) else ".bin"


async def build_remote_io(
    transfer: TransferStore, storage_root: Path, plan: SegmentPlan, job_id: uuid.UUID
) -> RemoteIO:
    """Põe clipe e legenda na área de troca e monta as URLs e o esperado do segmento."""
    project_id = plan.project_id
    input0 = transfer_key(project_id, job_id, f"input0{_clip_extension(plan)}")
    await transfer.upload(plan.clip_path, input0)
    inputs: list[dict[str, str]] = [
        {"name": "input0", "url": await transfer.presign_get(input0, expires_s=URL_EXPIRES_S)}
    ]
    keys = [input0]
    if plan.ass_text is not None:
        input1 = transfer_key(project_id, job_id, "input1.ass")
        staging = storage_root / STAGING_DIR
        staging.mkdir(parents=True, exist_ok=True)
        ass_file = staging / f"{job_id}-input1.ass"
        ass_file.write_text(plan.ass_text, encoding="utf-8")
        try:
            await transfer.upload(ass_file, input1)
        finally:
            ass_file.unlink(missing_ok=True)
        inputs.append(
            {"name": "input1", "url": await transfer.presign_get(input1, expires_s=URL_EXPIRES_S)}
        )
        keys.append(input1)
    output_key = transfer_key(project_id, job_id, OUTPUT_NAME)
    keys.append(output_key)
    expect = SegmentExpect(
        segment_hash=plan.digest,
        frame_count=plan.spec.frame_count,
        output_key=output_key,
        keys=tuple(keys),
    )
    return RemoteIO(
        args=remote_args(plan),
        inputs=inputs,
        output_url=await transfer.presign_put(output_key, expires_s=URL_EXPIRES_S),
        output_key=output_key,
        expect=expect,
    )


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def check_expected(
    expect: SegmentExpect, *, segment_hash: str, frame_count: int, output_key: str
) -> None:
    """Compara o que voltou com o que foi entregue (hash, quadros e chave de saída)."""
    if segment_hash != expect.segment_hash or frame_count != expect.frame_count:
        raise DomainError(
            code="agent.segment_mismatch",
            title="O segmento não é o que foi entregue",
            status=422,
        )
    if output_key != expect.output_key:
        raise output_mismatch("chave de saída de outro job")


async def ingest_output(
    ctx: JobContext,
    transfer: TransferStore,
    expect: SegmentExpect,
    payload: dict[str, Any],
    *,
    sha256: str,
    size_bytes: int,
    frame_count: int,
) -> dict[str, Any]:
    """Baixa a saída, confere tamanho, sha256 e quadros, e grava o segmento. Devolve o resultado.

    Chamador: sob a trava do job e com o estado relido (ver api/agents/complete.py).
    """
    if ctx.storage_root is None:
        raise DomainError(
            code="storage.not_configured", title="Raiz do storage ausente", status=500
        )
    info = await transfer.head(expect.output_key)
    if info is None or info.size_bytes != size_bytes:
        raise output_mismatch("arquivo ausente ou com tamanho diferente")

    upload_dir = ctx.storage_root / UPLOAD_DIR
    upload_dir.mkdir(parents=True, exist_ok=True)
    local = upload_dir / f"{ctx.job_id}-{uuid.uuid4().hex}.mp4"
    try:
        await transfer.download(expect.output_key, local)
        if sha256_file(local) != sha256:
            raise output_mismatch("sha256 diferente do enviado")
        if await count_frames(local) != expect.frame_count:
            raise output_mismatch("quadros diferentes do esperado")
        plan = await prepare_segment(ctx, payload)
        if not isinstance(plan, SegmentPlan):
            if plan.digest != expect.segment_hash:
                raise DomainError(code="agent.segment_mismatch", title="Segmento mudou", status=422)
            return {"cached": True, "segment_hash": plan.digest}
        if plan.digest != expect.segment_hash:
            raise DomainError(
                code="agent.segment_mismatch",
                title="Os ajustes do render mudaram depois do lease",
                status=422,
            )
        return await finalize_segment(ctx, plan, local)
    finally:
        local.unlink(missing_ok=True)


async def delete_objects(transfer: TransferStore, keys: tuple[str, ...]) -> None:
    """Limpeza da área de troca. Falha aqui não desfaz nada: o lifecycle é a rede de segurança."""
    for key in keys:
        try:
            await transfer.delete(key)
        except Exception:
            log.warning("transfer_cleanup_failed", key=key, exc_info=True)


__all__ = [
    "EXPECT_KEY",
    "SEGMENT_TYPE",
    "URL_EXPIRES_S",
    "RemoteIO",
    "SegmentExpect",
    "build_remote_io",
    "check_expected",
    "complete_lock",
    "delete_objects",
    "expected_of",
    "ingest_output",
    "output_mismatch",
    "remember_expect",
    "sha256_file",
]

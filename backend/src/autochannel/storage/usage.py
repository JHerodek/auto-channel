"""Uso de disco e cota (F1-T28, passo 3). Estados: `ok`, `alert` (≥ 80%), `full` (≥ 100%)."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from autochannel.db.models.asset import Asset
from autochannel.db.models.project import Project
from autochannel.jobs.errors import DeferredError
from autochannel.settings.service import SettingsService

ALERT_RATIO = 0.8
FULL_RATIO = 1.0
FULL_RETRY = timedelta(hours=1)
GB = 1024**3


@dataclass(frozen=True)
class UsageReport:
    total_bytes: int
    quota_bytes: int
    state: str
    by_project: list[dict[str, Any]] = field(default_factory=list)
    by_kind: dict[str, int] = field(default_factory=dict)

    @property
    def percent(self) -> float:
        return round(100 * self.total_bytes / self.quota_bytes, 1) if self.quota_bytes else 0.0


def usage_state(total_bytes: int, quota_bytes: int) -> str:
    if quota_bytes <= 0:
        return "full"
    ratio = total_bytes / quota_bytes
    if ratio >= FULL_RATIO:
        return "full"
    if ratio >= ALERT_RATIO:
        return "alert"
    return "ok"


async def quota_bytes(session: AsyncSession) -> int:
    values = (await SettingsService(session).resolve_for("storage")).values
    return int(values.get("quota_gb", 20)) * GB


async def disk_usage(session: AsyncSession) -> UsageReport:
    total = int(await session.scalar(select(func.coalesce(func.sum(Asset.size_bytes), 0))) or 0)
    quota = await quota_bytes(session)
    project_rows = await session.execute(
        select(Project.id, Project.name, func.coalesce(func.sum(Asset.size_bytes), 0))
        .join(Asset, Asset.project_id == Project.id, isouter=True)
        .group_by(Project.id, Project.name)
        .order_by(Project.name)
    )
    kind_rows = await session.execute(
        select(Asset.kind, func.coalesce(func.sum(Asset.size_bytes), 0)).group_by(Asset.kind)
    )
    return UsageReport(
        total_bytes=total,
        quota_bytes=quota,
        state=usage_state(total, quota),
        by_project=[
            {"project_id": str(pid), "name": name, "bytes": int(size)}
            for pid, name, size in project_rows.all()
        ],
        by_kind={kind: int(size) for kind, size in kind_rows.all()},
    )


async def ensure_space(session: AsyncSession, now: datetime) -> None:
    """Com o disco cheio, o job adia (sem gastar tentativa) em vez de gerar mais arquivos."""
    total = int(await session.scalar(select(func.coalesce(func.sum(Asset.size_bytes), 0))) or 0)
    if usage_state(total, await quota_bytes(session)) == "full":
        raise DeferredError(
            "storage.full", now + FULL_RETRY, "disco cheio: libere espaço em Configurações"
        )

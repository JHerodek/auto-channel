"""Job `backup.create` (F2-T08, passo 3): roda fora da requisição, com o banco em uso."""

import asyncio
from pathlib import Path
from typing import Any, cast

from sqlalchemy import select

from autochannel.backup.create import create_backup_sync
from autochannel.backup.manifest import AssetRef, Scope
from autochannel.config import data_paths, get_settings
from autochannel.db.base import utcnow
from autochannel.db.models.asset import Asset
from autochannel.jobs.errors import PermanentError
from autochannel.jobs.registry import JobContext, job_handler

SCOPES: frozenset[str] = frozenset({"data", "full"})


@job_handler("backup.create")
async def create_backup(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    scope = str(payload.get("scope", "data"))
    if scope not in SCOPES:
        raise PermanentError("backup.invalid_scope", "escopo de backup inválido")
    settings = get_settings()
    paths = data_paths(settings)
    async with ctx.session_factory() as session:
        rows = (
            await session.execute(
                select(
                    Asset.storage_key, Asset.kind, Asset.retention, Asset.sha256, Asset.size_bytes
                )
            )
        ).all()
    # Um arquivo pode ser referenciado por mais de um projeto: uma entrada por chave.
    refs = list(
        {
            key: AssetRef(key, kind, retention, sha, size)
            for key, kind, retention, sha, size in rows
        }.values()
    )
    target = await asyncio.to_thread(
        create_backup_sync,
        db_path=paths.db,
        storage_root=Path(settings.storage_root),
        backups_dir=paths.backups,
        assets=refs,
        scope=cast(Scope, scope),
        now=utcnow(),
    )
    return {"name": target.name, "size_bytes": target.stat().st_size, "scope": scope}

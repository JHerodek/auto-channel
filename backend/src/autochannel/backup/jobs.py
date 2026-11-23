"""Job `backup.create` (F2-T08, passo 3): roda fora da requisição, com o banco em uso."""

import asyncio
from pathlib import Path
from typing import Any, cast

from autochannel.backup.create import create_backup_sync, read_assets_sync
from autochannel.backup.manifest import Scope
from autochannel.config import data_paths, get_settings
from autochannel.db.base import utcnow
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
    # Os assets vêm da cópia do banco feita pelo próprio backup (não de uma consulta anterior):
    # o zip nunca referencia um asset criado depois do snapshot.
    target = await asyncio.to_thread(
        create_backup_sync,
        db_path=paths.db,
        storage_root=Path(settings.storage_root),
        backups_dir=paths.backups,
        assets=read_assets_sync,
        scope=cast(Scope, scope),
        now=utcnow(),
    )
    return {"name": target.name, "size_bytes": target.stat().st_size, "scope": scope}

"""Laço do despachante do Lambda (F6-T03b). Roda no lifespan só no `hybrid` com `lambda` na ordem.

Com agente online, o agente tem prioridade e o laço não despacha. Erros não derrubam o laço.
"""

import asyncio
import contextlib
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.agent.registry import any_agent_online
from autochannel.db.base import utcnow
from autochannel.render.backends.lambda_backend import LambdaSettings, dispatch_once
from autochannel.storage.transfer import TransferStore

IDLE_SLEEP_S = 2.0
log = structlog.get_logger()


async def run_lambda_dispatcher(
    session_factory: async_sessionmaker[AsyncSession],
    *,
    client: Any,
    transfer: TransferStore,
    storage_root: Any,
    settings: LambdaSettings,
    stop: asyncio.Event,
) -> None:
    while not stop.is_set():
        handled = False
        try:
            async with session_factory() as session:
                agents_online = await any_agent_online(session, utcnow())
            if not agents_online:
                handled = await dispatch_once(
                    session_factory,
                    client=client,
                    transfer=transfer,
                    storage_root=storage_root,
                    settings=settings,
                )
        except Exception as exc:
            log.warning("lambda_dispatch_error", error_type=type(exc).__name__)
        if not handled:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), timeout=IDLE_SLEEP_S)

"""Handlers de teste (só carregados no perfil dev ou nos testes)."""

import asyncio
from typing import Any

from autochannel.jobs.registry import JobContext, job_handler


@job_handler("test.echo")
async def echo(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    return payload


@job_handler("test.sleep")
async def sleep(ctx: JobContext, payload: dict[str, Any]) -> dict[str, Any]:
    seconds = float(payload.get("seconds", 1))
    steps = max(1, int(seconds))
    for index in range(steps):
        await asyncio.sleep(seconds / steps)
        await ctx.progress((index + 1) / steps, f"passo {index + 1}/{steps}")
    return {"slept": seconds}

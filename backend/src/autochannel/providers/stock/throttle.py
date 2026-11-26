"""Limitador por provedor de stock: cada banco de mídia passa pelo balde da PRÓPRIA cota.

O job da fila só tem um `rate_key`; sem isto, Pexels e Pixabay dividiriam o balde de um só.
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.jobs.ratelimit import RateLimiter, get_limits
from autochannel.providers.llm.errors import RateLimitedError
from autochannel.providers.stock.port import StockCandidate, StockMediaProvider

MAX_WAIT_S = 30.0  # espera maior (cota diária, penalidade): devolve 429 e o composto segue


class ThrottledStockProvider:
    def __init__(
        self,
        inner: StockMediaProvider,
        rate_key: str,
        session_factory: async_sessionmaker[AsyncSession],
        *,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], datetime],
    ) -> None:
        self.inner = inner
        self.name = inner.name
        self.rate_key = rate_key
        self._session_factory = session_factory
        self._sleep = sleep
        self._clock = clock

    async def _acquire(self) -> None:
        limiter = RateLimiter()
        for _ in range(3):
            async with self._session_factory() as session:
                decision = await limiter.acquire(
                    session, self.rate_key, get_limits(self.rate_key), now=self._clock()
                )
                await session.commit()
            if decision.allowed:
                return
            if decision.wait_seconds > MAX_WAIT_S:
                raise RateLimitedError(decision.wait_seconds)
            await self._sleep(decision.wait_seconds)
        raise RateLimitedError(None)

    async def search(
        self, query: str, *, min_width: int, orientation: str, per_page: int = 10
    ) -> list[StockCandidate]:
        await self._acquire()
        try:
            return await self.inner.search(
                query, min_width=min_width, orientation=orientation, per_page=per_page
            )
        except RateLimitedError as error:  # 429 real: penaliza o balde deste provedor
            async with self._session_factory() as session:
                await RateLimiter().on_rate_limited(
                    session, self.rate_key, error.retry_after_s or 60.0, now=self._clock()
                )
                await session.commit()
            raise

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        return await self.inner.download(candidate, dest)

"""Cache de 24 h das buscas de stock (exigência da API do Pixabay: requisições em cache por 24 h).

Fica FORA do limitador: um acerto de cache não gasta cota. Com `session_factory` o cache é
persistente (tabela `stock_search_cache`, sobrevive a reinício; expirados são apagados a cada
gravação). Sem ele (testes, ferramentas), vive na memória do processo. Se o banco falhar, a
busca segue sem cache persistente em vez de falhar.
"""

import hashlib
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from autochannel.db.models.stock_search_cache import StockSearchCache
from autochannel.providers.stock.port import StockCandidate, StockMediaProvider

CACHE_TTL = timedelta(hours=24)
MAX_ENTRIES = 512

_Key = tuple[str, str, int, str, int]
_Entry = tuple[datetime, list[StockCandidate]]


def _digest(key: _Key) -> str:
    return hashlib.sha256("\x1f".join(str(part) for part in key).encode()).hexdigest()


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


class CachedStockProvider:
    def __init__(
        self,
        inner: StockMediaProvider,
        *,
        clock: Callable[[], datetime],
        store: "OrderedDict[_Key, _Entry] | None" = None,
        ttl: timedelta = CACHE_TTL,
        session_factory: async_sessionmaker[AsyncSession] | None = None,
    ) -> None:
        self.inner = inner
        self.name = inner.name
        self._clock = clock
        self._store: OrderedDict[_Key, _Entry] = store if store is not None else _SHARED
        self._ttl = ttl
        self._session_factory = session_factory

    async def search(
        self, query: str, *, min_width: int, orientation: str, per_page: int = 10
    ) -> list[StockCandidate]:
        key: _Key = (self.name, query.strip().lower(), min_width, orientation, per_page)
        now = self._clock()
        cached = await self._load(key, now)
        if cached is not None:
            return cached
        found = await self.inner.search(
            query, min_width=min_width, orientation=orientation, per_page=per_page
        )
        await self._save(key, now, found)
        return found

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        return await self.inner.download(candidate, dest)

    async def _load(self, key: _Key, now: datetime) -> list[StockCandidate] | None:
        if self._session_factory is not None:
            try:
                async with self._session_factory() as session:
                    row = await session.get(StockSearchCache, _digest(key))
                    if row is not None and _aware(row.expires_at) > now:
                        return [StockCandidate(**item) for item in row.results]
                return None
            except (SQLAlchemyError, TypeError):
                pass  # banco indisponível ou linha antiga: cai na memória
        hit = self._store.get(key)
        if hit is not None and now - hit[0] < self._ttl:
            self._store.move_to_end(key)
            return list(hit[1])
        return None

    async def _save(self, key: _Key, now: datetime, found: list[StockCandidate]) -> None:
        if self._session_factory is not None:
            try:
                async with self._session_factory() as session:
                    await session.execute(
                        delete(StockSearchCache).where(StockSearchCache.expires_at <= now)
                    )
                    await session.merge(
                        StockSearchCache(
                            cache_key=_digest(key),
                            provider=self.name,
                            results=[asdict(candidate) for candidate in found],
                            created_at=now,
                            expires_at=now + self._ttl,
                        )
                    )
                    await session.commit()
                return
            except SQLAlchemyError:
                pass
        self._store[key] = (now, list(found))
        self._store.move_to_end(key)
        while len(self._store) > MAX_ENTRIES:
            self._store.popitem(last=False)


_SHARED: OrderedDict[_Key, _Entry] = OrderedDict()

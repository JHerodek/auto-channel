"""Cache de 24 h das buscas de stock (exigência da API do Pixabay: requisições em cache por 24 h).

Fica FORA do limitador: um acerto de cache não gasta cota. O cache vive no processo (a
instalação é de processo único); ao reiniciar, a primeira busca de cada termo vai à API de novo.
"""

from collections import OrderedDict
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from autochannel.providers.stock.port import StockCandidate, StockMediaProvider

CACHE_TTL = timedelta(hours=24)
MAX_ENTRIES = 512

_Key = tuple[str, str, int, str, int]
_Entry = tuple[datetime, list[StockCandidate]]


class CachedStockProvider:
    def __init__(
        self,
        inner: StockMediaProvider,
        *,
        clock: Callable[[], datetime],
        store: "OrderedDict[_Key, _Entry] | None" = None,
        ttl: timedelta = CACHE_TTL,
    ) -> None:
        self.inner = inner
        self.name = inner.name
        self._clock = clock
        self._store: OrderedDict[_Key, _Entry] = store if store is not None else _SHARED
        self._ttl = ttl

    async def search(
        self, query: str, *, min_width: int, orientation: str, per_page: int = 10
    ) -> list[StockCandidate]:
        key: _Key = (self.name, query.strip().lower(), min_width, orientation, per_page)
        now = self._clock()
        hit = self._store.get(key)
        if hit is not None and now - hit[0] < self._ttl:
            self._store.move_to_end(key)
            return list(hit[1])
        found = await self.inner.search(
            query, min_width=min_width, orientation=orientation, per_page=per_page
        )
        self._store[key] = (now, list(found))
        self._store.move_to_end(key)
        while len(self._store) > MAX_ENTRIES:
            self._store.popitem(last=False)
        return found

    async def download(self, candidate: StockCandidate, dest: Path) -> Path:
        return await self.inner.download(candidate, dest)


_SHARED: OrderedDict[_Key, _Entry] = OrderedDict()

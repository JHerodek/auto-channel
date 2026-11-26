"""Qual fonte de receita vale para cada dia (F4-T11, passo 4). Função pura, sem banco.

As entradas de cada fonte ficam gravadas (uma linha por fonte na chave natural), para a série
por fonte do painel. Na leitura, `pick_effective` escolhe o que conta:

1. **Fluxos do YouTube** (`youtube_api`, `studio_csv`): por **dia** vale a fonte de maior
   prioridade (`studio_csv` > `youtube_api`, pois o Studio é a fonte oficial), e entram **todos**
   os fluxos dela, de todas as publicações. A API só traz o total do canal (sem publicação) e o
   CSV pode vir por vídeo; decidir por (dia, publicação) somaria as duas fontes no mesmo dia.
2. **Lançamento manual** (`manual`) vale por fluxo: sobrescreve só o fluxo que informa, e os
   demais fluxos do YouTube continuam.

Resultado: `ads`, `other`, etc. de um dia nunca somam duas fontes do YouTube.
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal
from typing import Protocol
from uuid import UUID

PRIORITY: dict[str, int] = {"manual": 3, "studio_csv": 2, "youtube_api": 1}
YOUTUBE_SOURCES = frozenset({"studio_csv", "youtube_api"})


class EffectiveEntry(Protocol):
    @property
    def source(self) -> str: ...

    @property
    def stream(self) -> str: ...

    @property
    def occurred_on(self) -> date: ...

    @property
    def publication_id(self) -> UUID | None: ...

    @property
    def amount(self) -> Decimal: ...


def _priority(source: str) -> int:
    return PRIORITY.get(source, 0)


def pick_effective[E: EffectiveEntry](entries: Iterable[E]) -> list[E]:
    """Devolve as entradas que valem para o painel, ordenadas por dia, publicação e fluxo."""
    items = list(entries)
    best_youtube: dict[date, str] = {}
    for entry in items:
        if entry.source not in YOUTUBE_SOURCES:
            continue
        current = best_youtube.get(entry.occurred_on)
        if current is None or _priority(entry.source) > _priority(current):
            best_youtube[entry.occurred_on] = entry.source

    youtube_block = [
        entry
        for entry in items
        if entry.source in YOUTUBE_SOURCES and best_youtube[entry.occurred_on] == entry.source
    ]
    others = [entry for entry in items if entry.source not in YOUTUBE_SOURCES]

    chosen: dict[tuple[date, UUID | None, str], E] = {}
    for entry in [*youtube_block, *others]:
        slot = (entry.occurred_on, entry.publication_id, entry.stream)
        current_entry = chosen.get(slot)
        if current_entry is None or _priority(entry.source) > _priority(current_entry.source):
            chosen[slot] = entry
    return sorted(
        chosen.values(),
        key=lambda e: (e.occurred_on, str(e.publication_id or ""), e.stream),
    )

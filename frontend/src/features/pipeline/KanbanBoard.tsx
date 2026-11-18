import type { KeyboardEvent } from 'react';

import { COLUMN_IDS, groupByColumn } from './columns';
import type { ColumnId } from './columns';
import { ProductionCard } from './ProductionCard';
import type { CardAction, ProductionRow, RunningJob } from './ProductionCard';
import { t } from '@/lib/i18n';

interface Props {
  productions: ProductionRow[];
  slug: string;
  jobsByProduction: Map<string, RunningJob>;
  busy: boolean;
  onAction: (action: CardAction, production: ProductionRow) => void;
}

/** Esteira: uma coluna por grupo de estados, com contagem. Setas movem o foco entre os cartões. */
export function KanbanBoard({ productions, slug, jobsByProduction, busy, onAction }: Props) {
  const groups = groupByColumn(productions);

  function moveFocus(event: KeyboardEvent<HTMLDivElement>) {
    const keys = ['ArrowRight', 'ArrowLeft', 'ArrowDown', 'ArrowUp'];
    if (!keys.includes(event.key)) return;
    const cards = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('[data-card]'));
    const current = cards.indexOf(document.activeElement as HTMLElement);
    if (current === -1) return;
    event.preventDefault();
    const step = event.key === 'ArrowRight' || event.key === 'ArrowDown' ? 1 : -1;
    const next = cards[(current + step + cards.length) % cards.length];
    next?.focus();
  }

  return (
    // `tabIndex` + nome: a região rolável precisa ser alcançável pelo teclado, mesmo com a esteira vazia.
    <div
      role="region"
      aria-label={t('pipeline.board')}
      tabIndex={0}
      className="grid gap-4 overflow-x-auto md:grid-cols-4 xl:grid-cols-7"
      onKeyDown={moveFocus}
    >
      {COLUMN_IDS.map((column: ColumnId) => {
        const items = groups[column];
        const heading = `pipeline-column-${column}`;
        return (
          <section key={column} aria-labelledby={heading} className="min-w-[14rem] space-y-2">
            <h2 id={heading} className="flex items-center justify-between font-semibold">
              <span>{t(`pipeline.column.${column}`)}</span>
              <span className="text-sm text-muted">
                <span className="sr-only">{t('pipeline.count')}: </span>
                {items.length}
              </span>
            </h2>
            <div className="space-y-2">
              {items.map((production) => (
                <ProductionCard
                  key={production.id}
                  production={production}
                  slug={slug}
                  job={jobsByProduction.get(production.id) ?? null}
                  busy={busy}
                  onAction={onAction}
                />
              ))}
            </div>
          </section>
        );
      })}
    </div>
  );
}

import { t } from '@/lib/i18n';

import type { Transition } from './dropRules';
import type { ProductionRow } from './ProductionCard';

export const BULK_ACTIONS = [
  { event: 'approve_idea', labelKey: 'pipeline.bulk.approve' },
  { event: 'archive', labelKey: 'pipeline.bulk.archive' },
  { event: 'retry', labelKey: 'pipeline.bulk.retry' },
] as const;

/** Quantas das selecionadas não aceitam o evento (o estado de origem precisa estar na transição). */
export function rejectingCount(
  rows: readonly ProductionRow[],
  event: string,
  transitions: readonly Transition[],
): number {
  const transition = transitions.find((item) => item.event === event);
  if (!transition) return rows.length;
  return rows.filter((row) => !transition.from.includes(row.status)).length;
}

interface BulkBarProps {
  selected: ProductionRow[];
  transitions: readonly Transition[];
  busy: boolean;
  onRun: (event: string) => void;
  onClear: () => void;
}

/** Barra de ações em massa: só habilita o que **todas** as selecionadas aceitam; mostra quantas não aceitam. */
export function BulkBar({ selected, transitions, busy, onRun, onClear }: BulkBarProps) {
  if (selected.length === 0) return null;
  return (
    <div
      role="region"
      aria-label={t('pipeline.bulk.label')}
      className="sticky bottom-0 flex flex-wrap items-center gap-2 rounded-[var(--radius-control)] border border-border bg-surface p-3"
    >
      <span className="text-sm font-medium">
        <span role="status">
          {t('pipeline.bulk.selected').replace('{count}', String(selected.length))}
        </span>
      </span>
      {BULK_ACTIONS.map((action) => {
        const rejecting = rejectingCount(selected, action.event, transitions);
        const enabled = rejecting === 0;
        return (
          <span key={action.event} className="flex flex-col text-sm">
            <button
              type="button"
              disabled={busy || !enabled}
              aria-describedby={enabled ? undefined : `bulk-hint-${action.event}`}
              onClick={() => {
                onRun(action.event);
              }}
            >
              {t(action.labelKey)}
            </button>
            {enabled ? null : (
              <span id={`bulk-hint-${action.event}`} className="text-xs text-muted">
                {t('pipeline.bulk.rejecting').replace('{count}', String(rejecting))}
              </span>
            )}
          </span>
        );
      })}
      <button type="button" onClick={onClear} className="ml-auto">
        {t('pipeline.bulk.clear')}
      </button>
    </div>
  );
}

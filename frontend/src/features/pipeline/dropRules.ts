import { COLUMN_IDS, columnOf } from './columns';
import type { ColumnId } from './columns';
import { t } from '@/lib/i18n';

/** Uma transição da máquina de estados, como vem de `GET /api/v1/production-transitions`. */
export interface Transition {
  event: string;
  from: readonly string[];
  to: string;
}

export type DropResult = { ok: true; event: string } | { ok: false; reason: string };

function columnName(column: ColumnId): string {
  return t(`pipeline.column.${column}`);
}

/**
 * Pode soltar um cartão (estado `fromStatus`) na coluna `toColumn`? Usa a mesma tabela de transições
 * do backend: só vale o evento cujo destino cai na coluna. Função pura, sem I/O.
 */
export function canDrop(
  fromStatus: string,
  toColumn: ColumnId,
  transitions: readonly Transition[],
): DropResult {
  const fromColumn = columnOf(fromStatus);
  if (fromColumn === null) return { ok: false, reason: t('pipeline.drop.notAllowed') };
  if (fromColumn === toColumn) return { ok: false, reason: t('pipeline.drop.same') };

  const match = transitions.find(
    (transition) => transition.from.includes(fromStatus) && columnOf(transition.to) === toColumn,
  );
  if (match) return { ok: true, event: match.event };

  const backward = COLUMN_IDS.indexOf(toColumn) < COLUMN_IDS.indexOf(fromColumn);
  if (backward) {
    return {
      ok: false,
      reason: t('pipeline.drop.backward').replace('{column}', columnName(toColumn)),
    };
  }
  return { ok: false, reason: t('pipeline.drop.skip').replace('{column}', columnName(toColumn)) };
}

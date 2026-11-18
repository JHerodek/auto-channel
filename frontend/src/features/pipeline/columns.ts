/** Agrupamento da esteira por coluna (F1-T27, passo 1). Função pura, sem I/O. */

export type ColumnId =
  'ideas' | 'script' | 'production' | 'review' | 'scheduled' | 'published' | 'attention';

export const COLUMN_IDS: readonly ColumnId[] = [
  'ideas',
  'script',
  'production',
  'review',
  'scheduled',
  'published',
  'attention',
];

/** Estados de produção por coluna (ARQUITETURA §4.2). ARCHIVED não aparece na esteira. */
const COLUMN_STATES: Readonly<Record<ColumnId, readonly string[]>> = {
  ideas: ['IDEA', 'IDEA_APPROVED'],
  script: ['SCRIPTING', 'SCRIPT_REVIEW'],
  production: ['PRODUCING', 'STORYBOARD_REVIEW'],
  review: ['REVIEW'],
  scheduled: ['SCHEDULED', 'PUBLISHING'],
  published: ['PUBLISHED', 'EXPORTED'],
  attention: ['FAILED'],
};

const COLUMN_OF_STATE = new Map<string, ColumnId>(
  COLUMN_IDS.flatMap((column) => COLUMN_STATES[column].map((state) => [state, column] as const)),
);

/** Coluna de um estado, ou null se o estado não aparece na esteira (ex.: ARCHIVED). */
export function columnOf(status: string): ColumnId | null {
  return COLUMN_OF_STATE.get(status) ?? null;
}

/** Agrupa as produções por coluna, na ordem recebida. Estados ocultos ficam de fora. */
export function groupByColumn<T extends { status: string }>(
  items: readonly T[],
): Record<ColumnId, T[]> {
  const groups = Object.fromEntries(COLUMN_IDS.map((id) => [id, [] as T[]])) as Record<
    ColumnId,
    T[]
  >;
  for (const item of items) {
    const column = columnOf(item.status);
    if (column !== null) groups[column].push(item);
  }
  return groups;
}

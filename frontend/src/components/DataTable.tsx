import type { ReactNode } from 'react';

import { t } from '@/lib/i18n';

export interface Column<Row> {
  key: string;
  header: string;
  render: (row: Row) => ReactNode;
  sortable?: boolean;
}

export type SortState = { key: string; direction: 'asc' | 'desc' } | null;

interface DataTableProps<Row> {
  columns: Column<Row>[];
  rows: Row[];
  rowKey: (row: Row) => string;
  sort?: SortState;
  onSortChange?: (next: SortState) => void;
  emptyState: ReactNode;
  /** Nome acessível da tabela (e da lista de cartões, no celular). */
  label?: string;
}

/** Tabela com cabeçalhos ordenáveis (`aria-sort`); em telas estreitas vira lista de cartões. */
export function DataTable<Row>({
  columns,
  rows,
  rowKey,
  sort = null,
  onSortChange,
  emptyState,
  label,
}: DataTableProps<Row>) {
  if (rows.length === 0) return <>{emptyState}</>;

  function toggle(key: string) {
    if (!onSortChange) return;
    const direction = sort?.key === key && sort.direction === 'asc' ? 'desc' : 'asc';
    onSortChange({ key, direction });
  }

  return (
    <>
      {/* A região rolável precisa ser alcançável pelo teclado (axe: scrollable-region-focusable). */}
      <div
        className="hidden overflow-x-auto md:block"
        tabIndex={0}
        role={label ? 'region' : undefined}
        aria-label={label}
      >
        <table aria-label={label} className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-border">
              {columns.map((column) => {
                const ariaSort =
                  sort?.key === column.key
                    ? sort.direction === 'asc'
                      ? 'ascending'
                      : 'descending'
                    : undefined;
                return (
                  <th key={column.key} scope="col" aria-sort={ariaSort} className="px-2 py-2">
                    {column.sortable ? (
                      <button
                        type="button"
                        onClick={() => {
                          toggle(column.key);
                        }}
                        className="font-semibold"
                      >
                        {column.header}
                        {ariaSort === 'ascending' ? ' ▲' : ariaSort === 'descending' ? ' ▼' : ''}
                      </button>
                    ) : (
                      column.header
                    )}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={rowKey(row)} className="border-b border-border">
                {columns.map((column) => (
                  <td key={column.key} className="px-2 py-2 align-top">
                    {column.render(row)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ul className="space-y-2 md:hidden" aria-label={label ?? t('table.cards')}>
        {rows.map((row) => (
          <li key={rowKey(row)} className="rounded-[var(--radius-card)] border border-border p-3">
            {columns.map((column) => (
              <div key={column.key} className="flex justify-between gap-3 py-0.5 text-sm">
                <span className="text-muted">{column.header}</span>
                <span>{column.render(row)}</span>
              </div>
            ))}
          </li>
        ))}
      </ul>
    </>
  );
}

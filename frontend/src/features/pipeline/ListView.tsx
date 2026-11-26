import { useState } from 'react';

import { t } from '@/lib/i18n';

import { timeAgo } from './ProductionCard';
import type { ProductionRow } from './ProductionCard';
import { columnOf } from './columns';

type SortKey = 'title' | 'status' | 'updated';

interface ListViewProps {
  productions: ProductionRow[];
  selected: ReadonlySet<string>;
  onToggle: (id: string) => void;
  onToggleAll: (ids: string[]) => void;
  onOpen: (production: ProductionRow) => void;
}

/** Visão Lista da esteira: alternativa sem arrastar, com seleção, filtro por estado e ordenação. */
function SortMark({ active, direction }: { active: boolean; direction: 'asc' | 'desc' }) {
  if (!active) return null;
  return (
    <>
      <span aria-hidden="true"> {direction === 'asc' ? '▲' : '▼'}</span>
      <span className="sr-only">
        {' '}
        {direction === 'asc' ? t('pipeline.list.asc') : t('pipeline.list.desc')}
      </span>
    </>
  );
}

export function ListView({ productions, selected, onToggle, onToggleAll, onOpen }: ListViewProps) {
  const [statusFilter, setStatusFilter] = useState('all');
  const [sort, setSort] = useState<{ key: SortKey; direction: 'asc' | 'desc' }>({
    key: 'updated',
    direction: 'desc',
  });

  const statuses = Array.from(new Set(productions.map((item) => item.status))).sort();
  const rows = productions
    .filter((item) => statusFilter === 'all' || item.status === statusFilter)
    .sort((a, b) => {
      const factor = sort.direction === 'asc' ? 1 : -1;
      if (sort.key === 'title')
        return a.working_title.localeCompare(b.working_title, 'pt-BR') * factor;
      if (sort.key === 'status') return a.status.localeCompare(b.status) * factor;
      return (new Date(a.updated_at).getTime() - new Date(b.updated_at).getTime()) * factor;
    });

  const allIds = rows.map((item) => item.id);
  const allSelected = allIds.length > 0 && allIds.every((id) => selected.has(id));

  function sortBy(key: SortKey) {
    setSort((current) =>
      current.key === key
        ? { key, direction: current.direction === 'asc' ? 'desc' : 'asc' }
        : { key, direction: 'asc' },
    );
  }

  function ariaSort(key: SortKey): 'ascending' | 'descending' | 'none' {
    if (sort.key !== key) return 'none';
    return sort.direction === 'asc' ? 'ascending' : 'descending';
  }

  return (
    <div className="flex flex-col gap-3">
      <label className="flex w-fit items-center gap-2 text-sm text-muted">
        {t('pipeline.list.filterStatus')}
        <select
          value={statusFilter}
          onChange={(event) => {
            setStatusFilter(event.target.value);
          }}
          className="rounded-md border border-border bg-surface px-2 py-1 text-text"
        >
          <option value="all">{t('pipeline.list.allStatus')}</option>
          {statuses.map((status) => (
            <option key={status} value={status}>
              {t(`pipeline.status.${status}`)}
            </option>
          ))}
        </select>
      </label>
      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <caption className="sr-only">{t('pipeline.list.caption')}</caption>
          <thead>
            <tr className="border-b border-border text-muted">
              <th scope="col" className="p-2">
                <input
                  type="checkbox"
                  aria-label={t('pipeline.list.selectAll')}
                  checked={allSelected}
                  onChange={() => {
                    onToggleAll(allIds);
                  }}
                />
              </th>
              <th scope="col" aria-sort={ariaSort('title')} className="p-2">
                <button
                  type="button"
                  onClick={() => {
                    sortBy('title');
                  }}
                >
                  {t('pipeline.list.title')}

                  <SortMark active={sort.key === 'title'} direction={sort.direction} />
                </button>
              </th>
              <th scope="col" aria-sort={ariaSort('status')} className="p-2">
                <button
                  type="button"
                  onClick={() => {
                    sortBy('status');
                  }}
                >
                  {t('pipeline.list.status')}

                  <SortMark active={sort.key === 'status'} direction={sort.direction} />
                </button>
              </th>
              <th scope="col" aria-sort={ariaSort('updated')} className="p-2">
                <button
                  type="button"
                  onClick={() => {
                    sortBy('updated');
                  }}
                >
                  {t('pipeline.list.updated')}

                  <SortMark active={sort.key === 'updated'} direction={sort.direction} />
                </button>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((item) => {
              const column = columnOf(item.status);
              return (
                <tr key={item.id} className="border-b border-border">
                  <td className="p-2">
                    <input
                      type="checkbox"
                      aria-label={`${t('pipeline.list.select')}: ${item.working_title}`}
                      checked={selected.has(item.id)}
                      onChange={() => {
                        onToggle(item.id);
                      }}
                    />
                  </td>
                  <td className="p-2">
                    <button
                      type="button"
                      onClick={() => {
                        onOpen(item);
                      }}
                      className="text-left font-medium text-text underline-offset-2 hover:underline"
                    >
                      {item.working_title}
                    </button>
                  </td>
                  <td className="p-2">
                    {t(`pipeline.status.${item.status}`)}
                    {column === 'attention' ? (
                      <span className="ml-2 text-danger-fg">{t('pipeline.list.attention')}</span>
                    ) : null}
                  </td>
                  <td className="p-2 text-muted">{timeAgo(item.updated_at)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rows.length === 0 ? <p className="text-muted">{t('pipeline.list.empty')}</p> : null}
    </div>
  );
}

import { useMemo, useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';

import { api } from '@/api/client';
import { DataTable } from '@/components/DataTable';
import type { Column, SortState } from '@/components/DataTable';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { StatCard } from '@/components/StatCard';
import { useEventStream } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

import {
  ANALYTICS_RULES,
  useAnalyticsPublications,
  useAnalyticsSeries,
  useAnalyticsSummary,
} from './api';
import type { PublicationSort } from './api';
import { parseRange, rangeDates, RANGES } from './range';
import type { RangeKey } from './range';
import { InsightsPanel } from './InsightsPanel';
import { ViewsChart } from './ViewsChart';

const NUMBER = new Intl.NumberFormat('pt-BR');
const PERCENT = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const DEFAULT_SORT: SortState = { key: 'published_at', direction: 'desc' };
const SORTABLE_KEYS = new Set<PublicationSort>(['views', 'avg_view_pct', 'ctr', 'published_at']);

interface PublicationRow {
  publication_id: string;
  title: string;
  published_at: string;
  views: number;
  avg_view_pct: number;
  ctr: number | null;
}

/** Formata a data de publicação no fuso do projeto (`Intl`, nunca a data do navegador). */
export function formatPublished(iso: string, timeZone: string): string {
  return new Intl.DateTimeFormat('pt-BR', { dateStyle: 'medium', timeZone }).format(new Date(iso));
}

function toSort(key: string): PublicationSort {
  return SORTABLE_KEYS.has(key as PublicationSort) ? (key as PublicationSort) : 'published_at';
}

/** Tela Analytics (UI-UX §4.7, rota /p/:slug/analytics): cartões, série diária e tabela por vídeo. */
export default function AnalyticsPage() {
  useEventStream(undefined, ANALYTICS_RULES);
  const { slug = '' } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const range: RangeKey = parseRange(searchParams.get('range'));
  const period = useMemo(() => rangeDates(range, new Date()), [range]);
  const [sort, setSort] = useState<SortState>(DEFAULT_SORT);

  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';
  const timeZone = project?.timezone ?? 'UTC';

  const summary = useAnalyticsSummary(projectId, period);
  const series = useAnalyticsSeries(projectId, period);
  const publications = useAnalyticsPublications(
    projectId,
    period,
    toSort(sort?.key ?? 'published_at'),
    sort?.direction === 'asc' ? 'asc' : 'desc',
  );

  if (summary.isError || publications.isError) {
    return <QueryError message={t('analytics.load.failed')} />;
  }
  if (summary.data === undefined || publications.data === undefined) {
    return <p className="text-muted">{t('analytics.loading')}</p>;
  }

  const totals = summary.data;
  const deltas = totals.deltas;
  const rows = publications.data.items as PublicationRow[];

  const columns: Column<PublicationRow>[] = [
    { key: 'title', header: t('analytics.table.title'), render: (row) => row.title },
    {
      key: 'published_at',
      header: t('analytics.table.published'),
      render: (row) => formatPublished(row.published_at, timeZone),
    },
    {
      key: 'views',
      header: t('analytics.table.views'),
      sortable: true,
      render: (row) => NUMBER.format(row.views),
    },
    {
      key: 'avg_view_pct',
      header: t('analytics.table.retention'),
      sortable: true,
      render: (row) => `${PERCENT.format(row.avg_view_pct)}%`,
    },
    {
      key: 'ctr',
      header: t('analytics.table.ctr'),
      sortable: true,
      render: (row) => (row.ctr === null ? '—' : `${PERCENT.format(row.ctr * 100)}%`),
    },
  ];

  return (
    <section className="flex flex-col gap-6" aria-labelledby="analytics-title">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 id="analytics-title" className="text-2xl font-semibold text-text">
          {t('analytics.title')}
        </h1>
        <div role="group" aria-label={t('analytics.range.label')} className="flex gap-1">
          {(Object.keys(RANGES) as RangeKey[]).map((key) => (
            <button
              key={key}
              type="button"
              aria-pressed={range === key}
              onClick={() => {
                setSearchParams({ range: key });
              }}
              className={
                range === key
                  ? 'rounded-[var(--radius-control)] bg-accent px-3 py-1.5 text-sm text-on-accent'
                  : 'rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text hover:bg-surface-2'
              }
            >
              {t(`analytics.range.${key}`)}
            </button>
          ))}
        </div>
      </header>

      {totals.publications === 0 ? (
        <EmptyState
          title={t('analytics.empty.title')}
          description={t('analytics.empty.description')}
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-[1.6rem] sm:grid-cols-2 xl:grid-cols-4">
            <StatCard
              title={t('analytics.stat.views')}
              value={NUMBER.format(totals.views)}
              delta={deltas.views_pct}
            />
            <StatCard
              title={t('analytics.stat.watchHours')}
              value={NUMBER.format(Math.round(totals.watch_time_min / 60))}
              delta={deltas.watch_time_min_pct}
            />
            <StatCard
              title={t('analytics.stat.subs')}
              value={NUMBER.format(totals.subs_gained)}
              delta={deltas.subs_gained_pct}
            />
            <StatCard
              title={t('analytics.stat.retention')}
              value={`${PERCENT.format(totals.avg_view_pct)}%`}
              delta={deltas.avg_view_pct_pct}
            />
          </div>

          <ViewsChart points={series.data ?? []} />

          <div className="flex flex-col gap-2">
            <h2 id="analytics-table-title" className="text-lg font-semibold text-text">
              {t('analytics.table.label')}
            </h2>
            <DataTable
              columns={columns}
              rows={rows}
              rowKey={(row) => row.publication_id}
              sort={sort}
              onSortChange={setSort}
              emptyState={<p className="text-muted">{t('analytics.table.empty')}</p>}
              label={t('analytics.table.label')}
            />
          </div>
        </>
      )}

      {projectId !== '' ? <InsightsPanel projectId={projectId} /> : null}
    </section>
  );
}

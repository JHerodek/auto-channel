import { useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';

import { api } from '@/api/client';
import { DataTable } from '@/components/DataTable';
import type { Column, SortState } from '@/components/DataTable';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { StatCard } from '@/components/StatCard';
import { useEventStream } from '@/hooks/useEventStream';
import type { InvalidationRule } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

import { InsightsPanel } from './InsightsPanel';
import { RetentionChart } from './RetentionChart';
import { ViewsChart } from './ViewsChart';

const BASE = '/api/v1/projects/{project_id}/analytics';
const RANGES: Record<string, { days: number; labelKey: string }> = {
  '7d': { days: 7, labelKey: 'analytics.range.7d' },
  '28d': { days: 28, labelKey: 'analytics.range.28d' },
  '90d': { days: 90, labelKey: 'analytics.range.90d' },
};
const DEFAULT_RANGE = '28d';
const PERCENT = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 });
const NUMBER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
const SORT_KEYS = ['views', 'avg_view_pct', 'ctr'] as const;
type SortKey = (typeof SORT_KEYS)[number];

/** Ao chegar `analytics.updated`, as consultas da tela são refeitas (sem polling). */
const ANALYTICS_RULES: readonly InvalidationRule[] = [
  { event: 'analytics.updated', queryKey: ['get', `${BASE}/summary`] },
  { event: 'analytics.updated', queryKey: ['get', `${BASE}/series`] },
  { event: 'analytics.updated', queryKey: ['get', `${BASE}/publications`] },
];

/** Datas ISO (UTC) do período que termina hoje: `28d` cobre 28 dias contando hoje. */
export function rangeDates(range: string, today: Date = new Date()): { from: string; to: string } {
  const days = RANGES[range]?.days ?? 28;
  const to = today.toISOString().slice(0, 10);
  const start = new Date(today.getTime() - (days - 1) * 86_400_000);
  return { from: start.toISOString().slice(0, 10), to };
}

interface PublicationRow {
  publication_id: string;
  external_id: string;
  published_on: string;
  views: number;
  avg_view_pct: number;
  ctr: number;
  window: string;
}

/** Tela Analytics (UI-UX, rota /p/:slug/analytics). Métricas do YouTube são estimativas. */
export default function AnalyticsPage() {
  const { slug = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const rangeParam = params.get('range') ?? DEFAULT_RANGE;
  const range = rangeParam in RANGES ? rangeParam : DEFAULT_RANGE;
  const [sort, setSort] = useState<SortState>({ key: 'views', direction: 'desc' });
  const sortKey: SortKey = SORT_KEYS.find((key) => key === sort?.key) ?? 'views';

  useEventStream(undefined, ANALYTICS_RULES);
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';
  const { from, to } = rangeDates(range);
  const enabled = projectId !== '';

  const summary = api.useQuery(
    'get',
    `${BASE}/summary`,
    { params: { path: { project_id: projectId }, query: { from, to } } },
    { enabled },
  );
  const series = api.useQuery(
    'get',
    `${BASE}/series`,
    { params: { path: { project_id: projectId }, query: { from, to, metric: 'views' } } },
    { enabled },
  );
  const publications = api.useQuery(
    'get',
    `${BASE}/publications`,
    { params: { path: { project_id: projectId }, query: { from, to, sort: sortKey } } },
    { enabled },
  );

  // Retenção do vídeo mais visto do período (F4-T02b): a curva vem da produção dele.
  const topProductionId = publications.data?.items[0]?.production_id;
  const retention = api.useQuery(
    'get',
    `${BASE}/productions/{production_id}/retention`,
    { params: { path: { project_id: projectId, production_id: topProductionId ?? '' } } },
    { enabled: enabled && topProductionId !== undefined },
  );

  if (projects.isError) {
    return (
      <QueryError message={t('analytics.page.loadError')} onRetry={() => void projects.refetch()} />
    );
  }

  const setRange = (next: string) => {
    const copy = new URLSearchParams(params);
    copy.set('range', next);
    setParams(copy, { replace: true });
  };

  const rows = (publications.data?.items ?? []) as PublicationRow[];
  const s = summary.data;
  const noData = s !== undefined && s.views === 0 && rows.length === 0;

  const columns: Column<PublicationRow>[] = [
    { key: 'external_id', header: t('analytics.table.video'), render: (row) => row.external_id },
    {
      key: 'published_on',
      header: t('analytics.table.publishedOn'),
      render: (row) => row.published_on,
    },
    {
      key: 'views',
      header: t('analytics.table.views'),
      render: (row) => NUMBER.format(row.views),
      sortable: true,
    },
    {
      key: 'avg_view_pct',
      header: t('analytics.table.avgRetention'),
      render: (row) => PERCENT.format(row.avg_view_pct),
      sortable: true,
    },
    {
      key: 'ctr',
      header: t('analytics.table.ctr'),
      render: (row) => PERCENT.format(row.ctr),
      sortable: true,
    },
  ];

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold text-text">{t('analytics.page.title')}</h1>
        <div role="group" aria-label={t('analytics.range.label')} className="flex gap-2">
          {Object.entries(RANGES).map(([key, option]) => (
            <button
              key={key}
              type="button"
              aria-pressed={range === key}
              onClick={() => {
                setRange(key);
              }}
              className={
                range === key
                  ? 'rounded-[var(--radius-control)] bg-accent px-3 py-1 text-on-accent'
                  : 'rounded-[var(--radius-control)] border border-border px-3 py-1 text-text'
              }
            >
              {t(option.labelKey)}
            </button>
          ))}
        </div>
      </header>

      {noData ? (
        <EmptyState
          title={t('analytics.page.emptyTitle')}
          description={t('analytics.page.emptyDescription')}
        />
      ) : null}

      <section
        aria-label={t('analytics.stat.label')}
        className="grid grid-cols-2 gap-3 lg:grid-cols-4"
      >
        <StatCard
          label={t('analytics.stat.views')}
          value={s ? NUMBER.format(s.views) : '—'}
          deltaPct={s?.deltas.views_pct ?? null}
          hint={t('analytics.stat.estimate')}
        />
        <StatCard
          label={t('analytics.stat.watchMinutes')}
          value={s ? NUMBER.format(s.watch_time_min) : '—'}
          deltaPct={s?.deltas.watch_time_min_pct ?? null}
          hint={t('analytics.stat.estimate')}
        />
        <StatCard
          label={t('analytics.stat.avgRetention')}
          value={s ? PERCENT.format(s.avg_view_pct) : '—'}
          deltaPct={s?.deltas.avg_view_pct_pct ?? null}
          hint={t('analytics.stat.estimate')}
        />
        <StatCard
          label={t('analytics.stat.subsGained')}
          value={s ? NUMBER.format(s.subs_gained) : '—'}
          deltaPct={s?.deltas.subs_gained_pct ?? null}
          hint={t('analytics.stat.estimate')}
        />
      </section>

      {series.data && series.data.length > 0 ? (
        <section
          aria-label={t('analytics.views.section')}
          className="rounded-[var(--radius-card)] border border-border bg-surface p-4"
        >
          <ViewsChart data={series.data} label={t('analytics.views.chart')} />
        </section>
      ) : null}

      {retention.data && retention.data.curve.length > 0 ? (
        <section
          aria-labelledby="retencao-titulo"
          className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-border bg-surface p-4"
        >
          <h2 id="retencao-titulo" className="text-lg font-semibold text-text">
            {t('analytics.retention.title')}
          </h2>
          <p className="text-sm text-muted">{t('analytics.retention.estimateNote')}</p>
          <RetentionChart
            curve={retention.data.curve}
            markers={retention.data.markers}
            drops={retention.data.drops}
          />
        </section>
      ) : null}

      <InsightsPanel projectId={projectId} />

      <DataTable
        label={t('analytics.table.label')}
        columns={columns}
        rows={rows}
        rowKey={(row) => row.publication_id}
        sort={sort}
        onSortChange={setSort}
        emptyState={<p className="text-muted">{t('analytics.table.empty')}</p>}
      />
    </div>
  );
}

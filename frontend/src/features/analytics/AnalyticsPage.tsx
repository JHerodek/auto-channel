import { useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { DataTable } from '@/components/DataTable';
import type { Column, SortState } from '@/components/DataTable';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { StatCard } from '@/components/StatCard';
import { useEventStream } from '@/hooks/useEventStream';
import type { InvalidationRule } from '@/hooks/useEventStream';
import { fill } from '@/lib/format';
import { t } from '@/lib/i18n';

import { LoadingBlock } from '../charts/LoadingBlock';
import { useProjectBySlug } from '../charts/useProjectBySlug';
import { INSIGHTS_PATH, InsightsPanel } from './InsightsPanel';
import { RetentionChart } from './RetentionChart';
import { ViewsChart } from './ViewsChart';

const BASE = '/api/v1/projects/{project_id}/analytics';
const RANGES: Record<string, { days: number; labelKey: string }> = {
  '7d': { days: 7, labelKey: 'analytics.range.7d' },
  '28d': { days: 28, labelKey: 'analytics.range.28d' },
  '90d': { days: 90, labelKey: 'analytics.range.90d' },
};
// `as const` mantém o tipo literal da rota, para o cliente inferir a resposta do contrato OpenAPI.
const SUMMARY_PATH = `${BASE}/summary` as const;
const SERIES_PATH = `${BASE}/series` as const;
const PUBLICATIONS_PATH = `${BASE}/publications` as const;
const RETENTION_PATH = `${BASE}/productions/{production_id}/retention` as const;
const DEFAULT_RANGE = '28d';
const PERCENT = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 });
const NUMBER = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 0 });
const SORT_KEYS = ['views', 'avg_view_pct', 'ctr'] as const;
type SortKey = (typeof SORT_KEYS)[number];

/** Ao chegar `analytics.updated`, as consultas da tela são refeitas (sem polling). */
const ANALYTICS_RULES: readonly InvalidationRule[] = [
  { event: 'analytics.updated', queryKey: ['get', SUMMARY_PATH] },
  { event: 'analytics.updated', queryKey: ['get', SERIES_PATH] },
  { event: 'analytics.updated', queryKey: ['get', PUBLICATIONS_PATH] },
  { event: 'analytics.updated', queryKey: ['get', RETENTION_PATH] },
  { event: 'analytics.updated', queryKey: ['get', INSIGHTS_PATH] },
];

/** Dia civil (AAAA-MM-DD) de um instante no fuso dado. */
function civilDay(instant: Date, timeZone: string): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(instant);
}

/**
 * Datas ISO do período que termina hoje no fuso do projeto: `28d` cobre 28 dias contando hoje.
 * O início é calculado sobre a data civil, então horário de verão não desloca o dia.
 */
export function rangeDates(
  range: string,
  today: Date = new Date(),
  timeZone = 'UTC',
): { from: string; to: string } {
  const days = RANGES[range]?.days ?? 28;
  const to = civilDay(today, timeZone);
  const start = new Date(Date.parse(`${to}T00:00:00Z`) - (days - 1) * 86_400_000);
  return { from: start.toISOString().slice(0, 10), to };
}

type PublicationRow = components['schemas']['PublicationRow'];

/** Tela Analytics (UI-UX, rota /p/:slug/analytics). Métricas do YouTube são estimativas. */
export default function AnalyticsPage() {
  const { slug = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const rangeParam = params.get('range') ?? DEFAULT_RANGE;
  const range = rangeParam in RANGES ? rangeParam : DEFAULT_RANGE;
  const [sort, setSort] = useState<SortState>({ key: 'views', direction: 'desc' });
  const sortKey: SortKey = SORT_KEYS.find((key) => key === sort?.key) ?? 'views';

  useEventStream(undefined, ANALYTICS_RULES);
  const navigate = useNavigate();
  const { projects, project, projectId, notFound } = useProjectBySlug(slug);
  const { from, to } = rangeDates(range, new Date(), project?.timezone ?? 'UTC');
  const enabled = projectId !== '';

  const summary = api.useQuery(
    'get',
    SUMMARY_PATH,
    { params: { path: { project_id: projectId }, query: { from, to } } },
    { enabled },
  );
  const series = api.useQuery(
    'get',
    SERIES_PATH,
    { params: { path: { project_id: projectId }, query: { from, to, metric: 'views' } } },
    { enabled },
  );
  const publications = api.useQuery(
    'get',
    PUBLICATIONS_PATH,
    { params: { path: { project_id: projectId }, query: { from, to, sort: sortKey } } },
    { enabled },
  );

  // Retenção do vídeo mais visto do período (F4-T02b): consulta própria ordenada por views, para
  // não trocar de vídeo quando a pessoa reordena a tabela.
  const topVideos = api.useQuery(
    'get',
    PUBLICATIONS_PATH,
    { params: { path: { project_id: projectId }, query: { from, to, sort: 'views' } } },
    { enabled },
  );
  const topVideo = topVideos.data?.items[0];
  const retention = api.useQuery(
    'get',
    RETENTION_PATH,
    { params: { path: { project_id: projectId, production_id: topVideo?.production_id ?? '' } } },
    { enabled: enabled && topVideo !== undefined },
  );

  if (projects.isError) {
    return (
      <QueryError message={t('analytics.page.loadError')} onRetry={() => void projects.refetch()} />
    );
  }
  if (projects.isPending) return <LoadingBlock className="h-64" />;
  if (notFound) {
    return (
      <p role="status" className="text-sm text-muted">
        {t('analytics.page.notFound')}
      </p>
    );
  }

  const setRange = (next: string) => {
    const copy = new URLSearchParams(params);
    copy.set('range', next);
    setParams(copy, { replace: true });
  };

  const rows = publications.data?.items ?? [];
  const s = summary.data;
  const noData = s !== undefined && s.views === 0 && publications.isSuccess && rows.length === 0;

  const columns: Column<PublicationRow>[] = [
    {
      key: 'external_id',
      header: t('analytics.table.video'),
      render: (row) => (
        <>
          {row.title}
          <span className="block text-xs text-muted">{row.external_id}</span>
        </>
      ),
    },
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
          action={{
            label: t('analytics.page.emptyAction'),
            onClick: () => {
              void navigate(`/p/${slug}/pipeline`);
            },
          }}
        />
      ) : null}

      {summary.isError ? (
        <QueryError
          message={t('analytics.summary.loadError')}
          onRetry={() => void summary.refetch()}
        />
      ) : summary.isPending ? (
        <LoadingBlock className="h-24" />
      ) : (
        <section
          aria-label={t('analytics.stat.label')}
          className="grid grid-cols-2 gap-3 lg:grid-cols-4"
        >
          <StatCard
            label={t('analytics.stat.views')}
            value={NUMBER.format(summary.data.views)}
            deltaPct={summary.data.deltas.views_pct ?? null}
            hint={t('analytics.stat.estimate')}
          />
          <StatCard
            label={t('analytics.stat.watchMinutes')}
            value={NUMBER.format(summary.data.watch_time_min)}
            deltaPct={summary.data.deltas.watch_time_min_pct ?? null}
            hint={t('analytics.stat.estimate')}
          />
          <StatCard
            label={t('analytics.stat.avgRetention')}
            value={PERCENT.format(summary.data.avg_view_pct)}
            deltaPct={summary.data.deltas.avg_view_pct_pct ?? null}
            hint={t('analytics.stat.estimate')}
          />
          <StatCard
            label={t('analytics.stat.subsGained')}
            value={NUMBER.format(summary.data.subs_gained)}
            deltaPct={summary.data.deltas.subs_gained_pct ?? null}
            hint={t('analytics.stat.estimate')}
          />
        </section>
      )}

      <section
        aria-label={t('analytics.views.section')}
        className="rounded-[var(--radius-card)] border border-border bg-surface p-4"
      >
        {series.isError ? (
          <QueryError
            message={t('analytics.views.loadError')}
            onRetry={() => void series.refetch()}
          />
        ) : series.isPending ? (
          <LoadingBlock className="h-64" />
        ) : series.data.length === 0 ? (
          <p className="text-sm text-muted">{t('analytics.views.empty')}</p>
        ) : (
          <ViewsChart
            data={series.data}
            label={t('analytics.views.chart')}
            {...(project ? { fuso: project.timezone } : {})}
          />
        )}
      </section>

      {topVideo !== undefined || topVideos.isError ? (
        <section
          aria-labelledby="retencao-titulo"
          className="flex flex-col gap-3 rounded-[var(--radius-card)] border border-border bg-surface p-4"
        >
          <h2 id="retencao-titulo" className="text-lg font-semibold text-text">
            {topVideo
              ? fill(t('analytics.retention.heading'), {
                  video: topVideo.title
                    ? `${topVideo.title} (${topVideo.external_id})`
                    : topVideo.external_id,
                })
              : t('analytics.retention.title')}
          </h2>
          {topVideos.isError || retention.isError ? (
            <QueryError
              message={t('analytics.retention.loadError')}
              onRetry={() => {
                void topVideos.refetch();
                void retention.refetch();
              }}
            />
          ) : retention.isPending ? (
            <LoadingBlock className="h-64" />
          ) : retention.data.curve.length > 0 ? (
            <>
              <p className="text-sm text-muted">{t('analytics.retention.estimateNote')}</p>
              <RetentionChart
                curve={retention.data.curve}
                markers={retention.data.markers}
                drops={retention.data.drops}
              />
            </>
          ) : (
            <p className="text-sm text-muted">{t('analytics.retention.empty')}</p>
          )}
        </section>
      ) : null}

      <InsightsPanel projectId={projectId} />

      {publications.isError ? (
        <QueryError
          message={t('analytics.table.loadError')}
          onRetry={() => void publications.refetch()}
        />
      ) : publications.isPending ? (
        <LoadingBlock className="h-40" />
      ) : (
        <DataTable
          label={t('analytics.table.label')}
          columns={columns}
          rows={rows}
          rowKey={(row) => row.publication_id}
          sort={sort}
          onSortChange={setSort}
          emptyState={<p className="text-muted">{t('analytics.table.empty')}</p>}
        />
      )}
    </div>
  );
}

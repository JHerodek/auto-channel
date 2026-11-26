// Painel de Receita (F4-T13, UI-UX §4.7.1, rota /p/:slug/revenue). Os valores chegam em USD e são
// convertidos só para exibição (moeda e taxa das Configurações, F4-T19). A receita do YouTube é estimativa e pode ser revisada por alguns dias; o aviso fica sempre
// visível e cada valor estimado diz isso no texto.
import { useState } from 'react';
import { useParams, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';

import type { components } from '@/api/schema';

import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { StatCard } from '@/components/StatCard';
import { useEventStream } from '@/hooks/useEventStream';
import type { InvalidationRule } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

import { ByVideoTable } from './ByVideoTable';
import { OVERVIEW_QUERY_KEY } from '@/features/overview/overviewRules';

import { ImportCsvDialog } from './ImportCsvDialog';
import { ManualEntriesList } from './ManualEntriesList';
import { ManualEntryDialog } from './ManualEntryDialog';
import { MarginChart } from './MarginChart';
import { RevenueChart } from './RevenueChart';
import { formatPct } from './money';
import { useRevenueSettings } from './useRevenueSettings';
import { PERIOD_KEYS, periodFor, todayIn, type PeriodKey } from './periods';

const BASE = '/api/v1/projects/{project_id}/revenue';
const PERIOD_LABELS: Record<PeriodKey, string> = {
  month: t('revenue.page.period.month'),
  quarter: t('revenue.page.period.quarter'),
  year: t('revenue.page.period.year'),
};

/** Eventos `revenue.updated` (coleta diária) refazem as consultas da tela, sem polling. */
const REVENUE_RULES: readonly InvalidationRule[] = [
  { event: 'revenue.updated', queryKey: ['get', `${BASE}/summary`] },
  { event: 'revenue.updated', queryKey: ['get', `${BASE}/series`] },
  { event: 'revenue.updated', queryKey: ['get', `${BASE}/monthly`] },
  { event: 'revenue.updated', queryKey: ['get', `${BASE}/by-video`] },
];

/** Cartão com o selo "estimativa" (valor derivado de estimativas do YouTube). */
function EstimateCard({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="relative">
      <StatCard label={label} value={value} hint={hint} />
      <span
        role="note"
        aria-label={t('revenue.card.estimateBadgeLabel')}
        className="absolute right-3 top-9 rounded-[var(--radius-control)] border border-border px-1.5 text-xs text-muted"
      >
        {t('revenue.card.estimateBadge')}
      </span>
    </div>
  );
}

const REFRESH_PREFIXES = ['summary', 'series', 'monthly', 'by-video', 'entries'] as const;

function readPeriod(raw: string | null): PeriodKey {
  return (PERIOD_KEYS as readonly string[]).includes(raw ?? '') ? (raw as PeriodKey) : 'month';
}

export default function RevenuePage() {
  const { slug = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const period = readPeriod(params.get('periodo'));
  const [entryOpen, setEntryOpen] = useState(false);
  const [editing, setEditing] = useState<components['schemas']['EntryOut'] | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const queryClient = useQueryClient();

  useEventStream(undefined, REVENUE_RULES);
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';
  const { from, to } = periodFor(period, todayIn(project?.timezone ?? 'UTC'));
  const enabled = projectId !== '';
  const { defaultFxRate, displayCurrency, money } = useRevenueSettings(projectId);
  const path = { project_id: projectId };

  const summary = api.useQuery(
    'get',
    `${BASE}/summary`,
    { params: { path, query: { from, to } } },
    { enabled },
  );
  const series = api.useQuery(
    'get',
    `${BASE}/series`,
    { params: { path, query: { from, to, group: 'source' } } },
    { enabled },
  );
  const monthly = api.useQuery(
    'get',
    `${BASE}/monthly`,
    { params: { path, query: { from, to } } },
    { enabled },
  );
  const byVideo = api.useQuery(
    'get',
    `${BASE}/by-video`,
    { params: { path, query: { from, to } } },
    { enabled },
  );

  if (projects.isError || summary.isError) {
    return (
      <QueryError
        message={t('revenue.page.error')}
        onRetry={() => {
          void projects.refetch();
          void summary.refetch();
        }}
      />
    );
  }

  if (projects.data !== undefined && project === undefined) {
    return (
      <p role="alert" className="text-sm text-danger-fg">
        {t('revenue.page.projectNotFound')}
      </p>
    );
  }

  const setPeriod = (next: PeriodKey) => {
    const copy = new URLSearchParams(params);
    copy.set('periodo', next);
    setParams(copy, { replace: true });
  };

  const refresh = () => {
    for (const prefix of REFRESH_PREFIXES) {
      void queryClient.invalidateQueries({ queryKey: ['get', `${BASE}/${prefix}`] });
    }
    // A Visão Geral mostra a receita do mês de todos os projetos.
    void queryClient.invalidateQueries({ queryKey: OVERVIEW_QUERY_KEY });
  };

  const s = summary.data;
  const loading = projects.isPending || summary.isPending;
  const monetized = s?.monetized ?? true;
  const hasRevenue = s !== undefined && Number(s.revenue_usd) > 0;
  const estimatedShare = s?.estimated_share_pct ?? null;
  // Se uma consulta falhou, mostra as seções (com o erro e o retry) em vez de "sem dados".
  const showSections =
    hasRevenue ||
    (series.data?.days.length ?? 0) > 0 ||
    series.isError ||
    monthly.isError ||
    byVideo.isError;

  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold text-text">{t('revenue.page.title')}</h1>
        <div className="flex flex-wrap gap-2">
          <div role="group" aria-label={t('revenue.page.period.label')} className="flex gap-2">
            {PERIOD_KEYS.map((key) => (
              <button
                key={key}
                type="button"
                aria-pressed={period === key}
                onClick={() => {
                  setPeriod(key);
                }}
                className={`rounded-[var(--radius-control)] border px-3 py-1 text-sm ${
                  period === key
                    ? 'border-accent bg-accent text-on-accent'
                    : 'border-border bg-surface text-text'
                }`}
              >
                {PERIOD_LABELS[key]}
              </button>
            ))}
          </div>
          <button
            type="button"
            onClick={() => {
              setImportOpen(true);
            }}
            disabled={!enabled}
            className="rounded-[var(--radius-control)] border border-border bg-surface px-3 py-1 text-sm text-text disabled:opacity-50"
          >
            {t('revenue.page.import')}
          </button>
          <button
            type="button"
            onClick={() => {
              setEntryOpen(true);
            }}
            disabled={!enabled}
            className="rounded-[var(--radius-control)] bg-accent px-3 py-1 text-sm text-on-accent disabled:opacity-50"
          >
            {t('revenue.page.newEntry')}
          </button>
        </div>
      </header>

      <p className="text-sm text-muted">{t('revenue.page.estimateNotice')}</p>
      {s !== undefined && !monetized ? (
        <p
          role="status"
          className="rounded-[var(--radius-card)] border border-border bg-surface p-3 text-sm text-text"
        >
          {t('revenue.page.notMonetized')}{' '}
          <button
            type="button"
            onClick={() => {
              setImportOpen(true);
            }}
            className="text-accent underline"
          >
            {t('revenue.page.import')}
          </button>{' '}
          <button
            type="button"
            onClick={() => {
              setEntryOpen(true);
            }}
            className="text-accent underline"
          >
            {t('revenue.page.newEntry')}
          </button>
        </p>
      ) : null}
      {money.rateLabel !== null ? (
        <p role="note" className="text-sm text-muted">
          {t('revenue.page.fxUsed').replace('{rate}', money.rateLabel)}
        </p>
      ) : null}
      {money.missingRate ? (
        <p role="status" className="text-sm text-warning-fg">
          {t('revenue.page.fxMissing')}
        </p>
      ) : null}
      {s?.unconverted_count ? (
        <p role="status" className="text-sm text-warning-fg">
          {t('revenue.page.unconverted')}
        </p>
      ) : null}

      {loading ? (
        <Skeleton rows={3} label={t('revenue.page.loading')} />
      ) : (
        <section
          aria-label={t('revenue.page.title')}
          className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
        >
          <StatCard
            label={t('revenue.card.revenue')}
            value={money.format(s?.revenue_usd)}
            hint={
              estimatedShare !== null && Number(estimatedShare) > 0
                ? `${t('revenue.card.estimatedHint')}: ${formatPct(estimatedShare)}`
                : ''
            }
          />
          {monetized ? (
            <EstimateCard
              label={t('revenue.card.rpm')}
              value={money.format(s?.rpm)}
              hint={s?.rpm ? t('revenue.card.rpmHint') : t('revenue.card.rpmNoData')}
            />
          ) : null}
          {monetized ? (
            <EstimateCard
              label={t('revenue.card.cpm')}
              value={money.format(s?.cpm_avg)}
              hint={s?.cpm_avg ? t('revenue.card.cpmHint') : t('revenue.card.cpmNoData')}
            />
          ) : null}
          <StatCard
            label={t('revenue.card.perVideo')}
            value={money.format(s?.revenue_per_video_usd)}
            hint={
              s?.revenue_per_video_usd
                ? t('revenue.card.perVideoHint')
                : t('revenue.card.perVideoNoData')
            }
          />
          <StatCard
            label={t('revenue.card.cost')}
            value={money.format(s?.cost_usd)}
            hint={t('revenue.card.costHint')}
          />
          <EstimateCard
            label={t('revenue.card.margin')}
            value={s ? money.formatSigned(s.margin_usd) : money.format(null)}
            hint={`${t('revenue.card.marginHint')}${s?.margin_pct ? ` · ${formatPct(s.margin_pct, true)}` : ''}`}
          />
        </section>
      )}

      {loading ? null : showSections ? (
        <>
          <section aria-labelledby="revenue-chart-title" className="flex flex-col gap-2">
            <h2 id="revenue-chart-title" className="text-lg font-medium text-text">
              {t('revenue.chart.title')}
            </h2>
            {series.isPending ? (
              <Skeleton rows={2} />
            ) : series.isError ? (
              <QueryError
                message={t('revenue.page.error.chart')}
                onRetry={() => {
                  void series.refetch();
                }}
              />
            ) : (
              <RevenueChart
                days={series.data.days}
                keys={series.data.keys}
                group="source"
                money={money}
              />
            )}
          </section>
          <section aria-labelledby="margin-title" className="flex flex-col gap-2">
            <h2 id="margin-title" className="text-lg font-medium text-text">
              {t('revenue.margin.title')}
            </h2>
            {monthly.isPending ? (
              <Skeleton rows={2} />
            ) : monthly.isError ? (
              <QueryError
                message={t('revenue.page.error.monthly')}
                onRetry={() => {
                  void monthly.refetch();
                }}
              />
            ) : (
              <MarginChart months={monthly.data.months} money={money} />
            )}
          </section>
          <section aria-labelledby="video-title" className="flex flex-col gap-2">
            <h2 id="video-title" className="text-lg font-medium text-text">
              {t('revenue.video.title')}
            </h2>
            {byVideo.isPending ? (
              <Skeleton rows={2} />
            ) : byVideo.isError ? (
              <QueryError
                message={t('revenue.page.error.byVideo')}
                onRetry={() => {
                  void byVideo.refetch();
                }}
              />
            ) : (
              <ByVideoTable rows={byVideo.data.items} money={money} />
            )}
          </section>
        </>
      ) : (
        <EmptyState
          title={t('revenue.page.empty.title')}
          description={t('revenue.page.empty.description')}
          action={{
            label: t('revenue.page.empty.action'),
            onClick: () => {
              setEntryOpen(true);
            },
          }}
        />
      )}

      {enabled ? (
        <ManualEntriesList projectId={projectId} onEdit={setEditing} onDeleted={refresh} />
      ) : null}

      {importOpen ? (
        <ImportCsvDialog
          projectId={projectId}
          onImported={() => {
            setImportOpen(false);
            refresh();
          }}
          onCancel={() => {
            setImportOpen(false);
          }}
        />
      ) : null}
      {entryOpen ? (
        <ManualEntryDialog
          projectId={projectId}
          timezone={project?.timezone ?? 'UTC'}
          displayCurrency={displayCurrency}
          defaultFxRate={defaultFxRate}
          onSaved={() => {
            setEntryOpen(false);
            refresh();
          }}
          onCancel={() => {
            setEntryOpen(false);
          }}
        />
      ) : null}
      {editing !== null ? (
        <ManualEntryDialog
          projectId={projectId}
          entry={editing}
          timezone={project?.timezone ?? 'UTC'}
          displayCurrency={displayCurrency}
          defaultFxRate={defaultFxRate}
          onSaved={() => {
            setEditing(null);
            refresh();
          }}
          onCancel={() => {
            setEditing(null);
          }}
        />
      ) : null}
    </div>
  );
}

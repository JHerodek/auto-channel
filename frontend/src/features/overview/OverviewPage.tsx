// Visão Geral (UI-UX §4.1, rota "/"): indicadores globais, alertas, feed de atividade, cartão por
// projeto e "Primeiro vídeo". A atualização vem do SSE, sem polling.
import { useCallback, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';

import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { StatCard } from '@/components/StatCard';
import { useEventStream } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';
import { formatBytes } from '@/lib/format';
import { formatPct, formatSignedUsd, formatUsd } from '@/features/revenue/money';

import { LoadingBlock } from '../charts/LoadingBlock';
import { ActivityFeed, type ActivityItem } from './ActivityFeed';
import { AlertsPanel } from './AlertsPanel';
import { FirstVideoChecklist } from './FirstVideoChecklist';
import { overviewRules, type ActivityDraft } from './overviewRules';

const USD = new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'USD' });
const INTEGER = new Intl.NumberFormat('pt-BR');
const DISK_PERCENT = new Intl.NumberFormat('pt-BR', {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const FEED_LIMIT = 50;

export default function OverviewPage() {
  const navigate = useNavigate();
  const overview = api.useQuery('get', '/api/v1/overview');
  const cards = overview.data?.projects ?? [];
  const first = cards[0]?.project;
  // Soma em centavos inteiros: evita deriva de ponto flutuante. Só existe após o carregamento.
  const spentMonth = overview.data
    ? cards.reduce((sum, card) => sum + Math.round(card.spent_month_usd * 100), 0) / 100
    : null;
  const quota = overview.data?.quota;
  const disk = overview.data?.disk;
  const alerts = overview.data?.alerts ?? [];

  const [feed, setFeed] = useState<ActivityItem[]>([]);
  // Ids crescem a partir do item mais novo: sem ref, que o lint proíbe ler no render.
  const addActivity = useCallback((draft: ActivityDraft) => {
    setFeed((previous) => {
      const id = (previous[0]?.id ?? 0) + 1;
      return [{ ...draft, id }, ...previous].slice(0, FEED_LIMIT);
    });
  }, []);
  const rules = useMemo(() => overviewRules(addActivity), [addActivity]);
  useEventStream('/api/v1/events', rules);

  return (
    <div className="flex flex-col gap-8">
      <h1 className="text-2xl font-semibold text-text">{t('overview.title')}</h1>
      <FirstVideoChecklist slug={first?.slug} />

      <section aria-labelledby="stats-title" className="flex flex-col gap-2">
        <h2 id="stats-title" className="sr-only">
          {t('overview.stats.title')}
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <StatCard
            label={t('overview.stats.spent')}
            value={spentMonth === null ? '—' : USD.format(spentMonth)}
            hint={t('overview.stats.spentHint')}
          />
          <StatCard
            label={t('overview.stats.revenue')}
            value={formatUsd(overview.data?.revenue_month.revenue_usd)}
            hint={
              overview.data
                ? `${t('overview.stats.revenueHint')} · ${formatSignedUsd(overview.data.revenue_month.margin_usd)} (${formatPct(overview.data.revenue_month.margin_pct, true)})`
                : t('overview.stats.revenueHint')
            }
          />
          <StatCard
            label={t('overview.stats.quota')}
            value={
              quota
                ? `${INTEGER.format(quota.youtube_used)} / ${INTEGER.format(quota.youtube_limit)}`
                : '—'
            }
            hint={t('overview.stats.quotaHint')}
          />
          <StatCard
            label={t('overview.stats.disk')}
            value={
              disk ? `${formatBytes(disk.total_bytes)} / ${formatBytes(disk.quota_bytes)}` : '—'
            }
            hint={disk ? `${DISK_PERCENT.format(disk.percent)}%` : ''}
          />
        </div>
      </section>

      <section aria-labelledby="alerts-title" className="flex flex-col gap-2">
        <h2 id="alerts-title" className="text-lg font-medium text-text">
          {t('overview.alert.title')}
        </h2>
        {overview.isError ? (
          <QueryError
            message={t('overview.loadError')}
            onRetry={() => {
              void overview.refetch();
            }}
          />
        ) : overview.isPending ? (
          <LoadingBlock className="h-12" />
        ) : (
          <AlertsPanel alerts={alerts} />
        )}
      </section>

      <section aria-labelledby="channels-title" className="flex flex-col gap-2">
        <h2 id="channels-title" className="text-lg font-medium text-text">
          {t('overview.channels')}
        </h2>
        {overview.isError ? null : overview.isPending ? (
          <LoadingBlock className="h-24" />
        ) : cards.length === 0 ? (
          <EmptyState
            title={t('overview.noChannelsTitle')}
            description={t('overview.noChannels')}
            action={{
              label: t('overview.newProject'),
              onClick: () => {
                void navigate('/projects/new');
              },
            }}
          />
        ) : (
          <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {cards.map((card) => (
              <li
                key={card.project.id}
                className="flex flex-col gap-2 rounded-[var(--radius-card)] border border-t-4 border-border bg-surface p-4"
                style={
                  card.project.accent_color
                    ? { borderTopColor: card.project.accent_color }
                    : undefined
                }
              >
                <Link
                  to={`/p/${card.project.slug}/pipeline`}
                  className="font-medium text-accent-fg underline"
                >
                  {card.project.name}
                </Link>
                <p className="text-sm text-muted">
                  {INTEGER.format(card.pending_approvals)} {t('overview.project.pending')}
                </p>
                <p className="text-sm text-muted">
                  {USD.format(card.spent_month_usd)} {t('overview.project.spent')}
                </p>
                <p className="text-sm text-muted">
                  {formatUsd(card.revenue_month_usd)} {t('overview.project.revenue')}{' '}
                  <Link to={`/p/${card.project.slug}/revenue`} className="text-accent-fg underline">
                    {t('overview.project.revenueLink')}
                  </Link>
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <ActivityFeed items={feed} />
    </div>
  );
}

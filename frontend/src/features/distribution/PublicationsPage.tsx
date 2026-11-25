// Tela Publicações (UI-UX `/p/:slug/distribution`, F5-T11): cotas por conta e a lista de publicações.
import { useMemo } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';

import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { useEventStream } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

import { AccountsPanel } from './AccountsPanel';
import { PublicationsTable } from './PublicationsTable';
import {
  FOCUS_RING,
  PLATFORM_OPTIONS,
  STATUS_OPTIONS,
  parsePlatform,
  parseStatus,
  publicationRules,
} from './shared';
import { usePublications } from './usePublications';

export default function PublicationsPage() {
  const { slug = '' } = useParams();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);

  if (projects.isError) {
    return (
      <QueryError message={t('distribution.loadError')} onRetry={() => void projects.refetch()} />
    );
  }
  if (projects.isPending) return <Skeleton rows={3} />;
  if (!project) return <p className="text-muted">{t('distribution.projectMissing')}</p>;
  return <PublicationsView projectId={project.id} slug={slug} timeZone={project.timezone} />;
}

function PublicationsView({
  projectId,
  slug,
  timeZone,
}: {
  projectId: string;
  slug: string;
  timeZone: string;
}) {
  const rules = useMemo(() => publicationRules(projectId), [projectId]);
  useEventStream(undefined, rules);
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const platform = parsePlatform(params.get('platform'));
  const status = parseStatus(params.get('status'));

  // Filtros na URL: a tela volta ao mesmo recorte ao recarregar ou compartilhar o link.
  const publications = usePublications(projectId, platform, status);

  function setFilter(key: 'platform' | 'status', value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next);
  }

  const rows = publications.data?.pages.flatMap((page) => page.items) ?? [];
  const filtered = platform !== '' || status !== '';
  const emptyState = filtered ? (
    <div className="flex flex-col items-start gap-2">
      <p className="text-muted">{t('distribution.empty.filtered')}</p>
      <button
        type="button"
        onClick={() => {
          setParams(new URLSearchParams());
        }}
        className={`rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text ${FOCUS_RING}`}
      >
        {t('distribution.filter.clear')}
      </button>
    </div>
  ) : (
    <EmptyState
      title={t('distribution.empty.title')}
      description={t('distribution.empty.description')}
      action={{
        label: t('distribution.empty.action'),
        onClick: () => {
          void navigate(`/p/${slug}/pipeline`);
        },
      }}
    />
  );
  const selectClass = `rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1 text-text ${FOCUS_RING}`;

  return (
    <section className="space-y-6">
      <header className="space-y-1">
        <h1 className="text-lg font-semibold">{t('distribution.title')}</h1>
        <p className="text-sm text-muted">{t('distribution.intro')}</p>
      </header>

      <AccountsPanel projectId={projectId} slug={slug} timeZone={timeZone} />

      <div className="flex flex-wrap gap-3">
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted">{t('distribution.filter.platform')}</span>
          <select
            value={platform}
            onChange={(event) => {
              setFilter('platform', event.target.value);
            }}
            className={selectClass}
          >
            <option value="">{t('distribution.filter.all')}</option>
            {PLATFORM_OPTIONS.map(({ value, label }) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          <span className="text-muted">{t('distribution.filter.status')}</span>
          <select
            value={status}
            onChange={(event) => {
              setFilter('status', event.target.value);
            }}
            className={selectClass}
          >
            <option value="">{t('distribution.filter.all')}</option>
            {STATUS_OPTIONS.map(({ value, label }) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>

      {publications.isPending ? (
        <Skeleton rows={4} label={t('distribution.list.loading')} />
      ) : publications.data === undefined ? (
        <QueryError
          message={t('distribution.loadError')}
          onRetry={() => void publications.refetch()}
        />
      ) : (
        <>
          <PublicationsTable
            rows={rows}
            projectId={projectId}
            timeZone={timeZone}
            emptyState={emptyState}
          />
          {publications.isFetchNextPageError ? (
            <QueryError
              message={t('distribution.loadMoreError')}
              onRetry={() => void publications.fetchNextPage()}
            />
          ) : null}
          {publications.hasNextPage ? (
            <button
              type="button"
              disabled={publications.isFetchingNextPage}
              aria-busy={publications.isFetchingNextPage}
              onClick={() => void publications.fetchNextPage()}
              className={`rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50 ${FOCUS_RING}`}
            >
              {t('distribution.loadMore')}
            </button>
          ) : null}
        </>
      )}
    </section>
  );
}

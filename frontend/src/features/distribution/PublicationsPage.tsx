// Tela Publicações (UI-UX `/p/:slug/distribution`, F5-T11): cotas por conta e a lista de publicações.
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';

import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { useEventStream } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

import { AccountsPanel } from './AccountsPanel';
import { PublicationsTable } from './PublicationsTable';
import { PUBLICATION_RULES, PUBLICATIONS_PATH, platformName } from './shared';

const PLATFORM_OPTIONS = ['youtube', 'tiktok', 'instagram', 'facebook', 'x'];
const STATUS_OPTIONS = [
  'queued',
  'uploading',
  'scheduled_remote',
  'private_unaudited',
  'uploaded',
  'failed',
];

export default function PublicationsPage() {
  useEventStream(undefined, PUBLICATION_RULES);
  const { slug = '' } = useParams();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);

  if (projects.isError) {
    return (
      <QueryError message={t('distribution.loadError')} onRetry={() => void projects.refetch()} />
    );
  }
  if (projects.isPending) return <p className="text-muted">{t('app.loading')}</p>;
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
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const platform = params.get('platform') ?? '';
  const status = params.get('status') ?? '';

  // Filtros na URL: a tela volta ao mesmo recorte ao recarregar ou compartilhar o link.
  const query: { limit: number; platform?: string; status?: string } = { limit: 50 };
  if (platform) query.platform = platform;
  if (status) query.status = status;
  const publications = api.useQuery('get', PUBLICATIONS_PATH, {
    params: { path: { project_id: projectId }, query },
  });

  function setFilter(key: 'platform' | 'status', value: string) {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next);
  }

  const rows = publications.data?.items ?? [];
  const filtered = platform !== '' || status !== '';
  const emptyState = filtered ? (
    <p className="text-muted">{t('distribution.empty.title')}</p>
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
            className="rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1 text-text"
          >
            <option value="">{t('distribution.filter.all')}</option>
            {PLATFORM_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {platformName(value)}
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
            className="rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1 text-text"
          >
            <option value="">{t('distribution.filter.all')}</option>
            {STATUS_OPTIONS.map((value) => (
              <option key={value} value={value}>
                {t(`distribution.pubStatus.${value}`)}
              </option>
            ))}
          </select>
        </label>
      </div>

      {publications.isError ? (
        <QueryError
          message={t('distribution.loadError')}
          onRetry={() => void publications.refetch()}
        />
      ) : publications.isPending ? (
        <p className="text-muted">{t('app.loading')}</p>
      ) : (
        <PublicationsTable
          rows={rows}
          projectId={projectId}
          timeZone={timeZone}
          emptyState={emptyState}
        />
      )}
    </section>
  );
}

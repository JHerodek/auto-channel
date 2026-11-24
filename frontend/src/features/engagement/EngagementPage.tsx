import { useState } from 'react';
import { useParams } from 'react-router-dom';

import { api } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

import type { CommentRow } from './CommentCard';
import { COMMENTS_PATH, CommentCard } from './CommentCard';

// TODO(F3-T28): documentar a tela de Comentários no manual (docs/manual/).
const FILTERS = [
  { key: 'all', status: null },
  { key: 'new', status: 'new' },
  { key: 'drafted', status: 'drafted' },
  { key: 'flagged', status: 'flagged' },
] as const;

type FilterKey = (typeof FILTERS)[number]['key'];

/** Comentários (rota /p/:slug/engagement): caixa de entrada com filtros, rascunho e aprovação. */
export default function EngagementPage() {
  const { slug = '' } = useParams();
  const [filter, setFilter] = useState<FilterKey>('all');
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const projectId = projects.data?.items.find((item) => item.slug === slug)?.id ?? '';
  const active = FILTERS.find((item) => item.key === filter) ?? FILTERS[0];

  const comments = api.useQuery(
    'get',
    COMMENTS_PATH,
    {
      params: {
        path: { project_id: projectId },
        query: { status: active.status, limit: 50 },
      },
    },
    { enabled: projectId !== '' },
  );

  if (projects.isError || comments.isError) {
    return (
      <QueryError
        message={t('engagement.loadFailed')}
        onRetry={() => {
          void projects.refetch();
          void comments.refetch();
        }}
      />
    );
  }
  if (projects.isPending) return <p className="text-muted">{t('engagement.loading')}</p>;
  if (projectId === '') return <p className="text-muted">{t('engagement.projectNotFound')}</p>;

  const rows = (comments.data ?? []) as CommentRow[];

  return (
    <section className="flex flex-col gap-4">
      <h1 className="text-xl font-semibold">{t('engagement.title')}</h1>
      <div role="group" aria-label={t('engagement.filter.label')} className="flex flex-wrap gap-2">
        {FILTERS.map((item) => (
          <button
            key={item.key}
            type="button"
            aria-pressed={filter === item.key}
            onClick={() => {
              setFilter(item.key);
            }}
            className={
              filter === item.key
                ? 'rounded-md border border-accent bg-surface-2 px-3 py-1 text-sm font-medium text-text focus-visible:ring-2 focus-visible:ring-accent'
                : 'rounded-md border border-border px-3 py-1 text-sm text-text focus-visible:ring-2 focus-visible:ring-accent'
            }
          >
            {t(`engagement.filter.${item.key}`)}
          </button>
        ))}
      </div>

      {comments.isPending ? <p className="text-muted">{t('engagement.loading')}</p> : null}
      {comments.isSuccess && rows.length === 0 ? (
        <p className="text-muted">{t('engagement.empty')}</p>
      ) : null}

      <ul className="flex flex-col gap-4">
        {rows.map((comment) => (
          <li key={comment.id}>
            <CommentCard projectId={projectId} comment={comment} />
          </li>
        ))}
      </ul>
    </section>
  );
}

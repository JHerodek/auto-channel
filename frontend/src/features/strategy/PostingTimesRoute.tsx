// Rota /p/:slug/strategy/posting-times: resolve o projeto pelo slug e entrega id e fuso ao heatmap.
import { useParams } from 'react-router-dom';

import { api } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

import PostingTimesTab from './PostingTimesTab';

export default function PostingTimesRoute() {
  const { slug = '' } = useParams();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  if (projects.isError) {
    return (
      <QueryError
        message={t('strategy.posting.error')}
        onRetry={() => {
          void projects.refetch();
        }}
      />
    );
  }
  const project = projects.data?.items.find((item) => item.slug === slug);
  if (!project) {
    return (
      <p role="status" className="text-sm text-muted">
        {projects.data ? t('strategy.posting.projectNotFound') : t('strategy.posting.loading')}
      </p>
    );
  }
  return <PostingTimesTab projectId={project.id} timeZone={project.timezone} />;
}

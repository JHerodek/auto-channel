import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

import { RetentionChart } from './RetentionChart';

const RETENTION_PATH =
  '/api/v1/projects/{project_id}/productions/{production_id}/analytics/retention';

interface RetentionTabProps {
  projectId: string;
  productionId: string;
}

/** Aba Retenção do Estúdio (`?tab=analytics`, F4-T02b): curva do vídeo com marcadores de cena. */
export function RetentionTab({ projectId, productionId }: RetentionTabProps) {
  const retention = api.useQuery(
    'get',
    RETENTION_PATH,
    { params: { path: { project_id: projectId, production_id: productionId } } },
    { enabled: projectId !== '' && productionId !== '' },
  );

  if (retention.isError) return <QueryError message={t('retention.load.failed')} />;
  if (retention.data === undefined) return <p className="text-muted">{t('retention.loading')}</p>;

  const data = retention.data;
  if (data.curve.length === 0) {
    return (
      <EmptyState
        title={t('retention.empty.title')}
        description={t('retention.empty.description')}
      />
    );
  }

  return (
    <section aria-labelledby="retention-title" className="flex flex-col gap-4">
      <h2 id="retention-title" className="text-lg font-semibold text-text">
        {t('retention.title')}
      </h2>
      <RetentionChart curve={data.curve} markers={data.markers} drops={data.drops} />
    </section>
  );
}

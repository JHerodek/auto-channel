import { useState } from 'react';
import { useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';

import { KanbanBoard } from './KanbanBoard';
import type { CardAction, ProductionRow, RunningJob } from './ProductionCard';
import { PRODUCTIONS_PATH, usePipelineEvents } from './usePipelineEvents';

const RUNNING = new Set(['queued', 'leased']);

// TODO(F1-T31): documentar a esteira no capítulo Produção do manual.
/** Esteira do projeto (rota /p/:slug/pipeline): colunas por estado, atualizada por SSE. */
export default function PipelinePage() {
  usePipelineEvents();
  const { slug = '' } = useParams();
  const queryClient = useQueryClient();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';

  const productions = api.useQuery(
    'get',
    PRODUCTIONS_PATH,
    { params: { path: { project_id: projectId }, query: { limit: 200 } } },
    { enabled: projectId !== '' },
  );
  const jobs = api.useQuery('get', '/api/v1/jobs', { params: { query: { limit: 200 } } });
  const act = api.useMutation(
    'post',
    '/api/v1/projects/{project_id}/productions/{production_id}/actions/{action}',
  );
  const [failure, setFailure] = useState<string | null>(null);

  const rows = (productions.data?.items ?? []) as ProductionRow[];
  // Progresso só dos jobs ainda em andamento, indexado pela produção a que pertencem.
  const jobsByProduction = new Map<string, RunningJob>();
  for (const job of jobs.data?.items ?? []) {
    if (job.production_id && RUNNING.has(job.status)) {
      jobsByProduction.set(job.production_id, {
        progress: job.progress,
        progress_message: job.progress_message,
      });
    }
  }

  function runAction(action: CardAction, production: ProductionRow) {
    setFailure(null);
    act.mutate(
      { params: { path: { project_id: projectId, production_id: production.id, action } } },
      {
        onSuccess: () => {
          void queryClient.invalidateQueries({ queryKey: ['get', PRODUCTIONS_PATH] });
        },
        onError: () => {
          setFailure(t('pipeline.actionFailed'));
        },
      },
    );
  }

  if (projects.isError) return <QueryError message={t('pipeline.loadError')} />;
  if (productions.isError) {
    return (
      <QueryError message={t('pipeline.loadError')} onRetry={() => void productions.refetch()} />
    );
  }

  return (
    <section className="space-y-4 p-4">
      <header>
        <h1 className="text-2xl font-semibold">{t('pipeline.title')}</h1>
      </header>
      {failure ? (
        <p role="alert" className="text-danger">
          {failure}
        </p>
      ) : null}
      <KanbanBoard
        productions={rows}
        slug={slug}
        jobsByProduction={jobsByProduction}
        busy={act.isPending}
        onAction={runAction}
      />
    </section>
  );
}

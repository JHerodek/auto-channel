import { useState } from 'react';
import { useNavigate, useParams, useSearchParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toaster';
import { useHotkey } from '@/hooks/useHotkey';
import { t } from '@/lib/i18n';

import { BulkBar } from './BulkBar';
import { KanbanBoard } from './KanbanBoard';
import { ListView } from './ListView';
import type { Transition } from './dropRules';
import type { CardAction, ProductionRow, RunningJob } from './ProductionCard';
import { PRODUCTIONS_PATH, usePipelineEvents } from './usePipelineEvents';

const RUNNING = new Set(['queued', 'leased']);
const BULK_PATH = '/api/v1/projects/{project_id}/productions/actions/bulk';

/** Esteira do projeto (rota /p/:slug/pipeline): Kanban ou Lista (`?view=list`), atualizada por SSE. */
export default function PipelinePage() {
  usePipelineEvents();
  const { slug = '' } = useParams();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const view = searchParams.get('view') === 'list' ? 'list' : 'kanban';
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
  // Só os jobs deste projeto: o progresso dos cartões não deve vir de outro canal.
  const jobs = api.useQuery(
    'get',
    '/api/v1/jobs',
    { params: { query: { limit: 200, project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const toast = useToast();
  const act = api.useMutation(
    'post',
    '/api/v1/projects/{project_id}/productions/{production_id}/actions/{action}',
  );
  const bulk = api.useMutation('post', BULK_PATH);
  // Mapa de transições do backend: a mesma regra valida o arrasto na tela (dropRules).
  const transitionsQuery = api.useQuery('get', '/api/v1/production-transitions');
  // O tipo gerado é genérico (chaves desconhecidas); a forma é a de `Transition`.
  const transitions = (transitionsQuery.data ?? []) as unknown as Transition[];
  const [failure, setFailure] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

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

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ['get', PRODUCTIONS_PATH] });
  }

  function runAction(action: CardAction, production: ProductionRow) {
    setFailure(null);
    act.mutate(
      { params: { path: { project_id: projectId, production_id: production.id, action } } },
      {
        onSuccess: () => {
          toast.show(t('pipeline.actionDone'), 'success');
          refresh();
        },
        onError: () => {
          setFailure(t('pipeline.actionFailed'));
        },
      },
    );
  }

  /** Um evento aplicado a um ou mais ids; o resultado vem por item (parcial permitido). */
  function runBulk(ids: string[], event: string) {
    setFailure(null);
    bulk.mutate(
      { params: { path: { project_id: projectId } }, body: { ids, event } },
      {
        onSuccess: (response) => {
          const failed = response.results.filter((item) => !item.ok);
          if (failed.length > 0) {
            setFailure(
              t('pipeline.bulk.partial')
                .replace('{failed}', String(failed.length))
                .replace('{total}', String(response.results.length))
                .replace('{reason}', failed[0]?.error ?? t('pipeline.actionFailed')),
            );
          }
          if (failed.length === 0) toast.show(t('pipeline.bulk.done'), 'success');
          setSelectedIds(new Set(failed.map((item) => item.id)));
          refresh();
        },
        onError: () => {
          setFailure(t('pipeline.actionFailed'));
        },
      },
    );
  }

  function setView(next: 'kanban' | 'list') {
    setSearchParams(next === 'list' ? { view: 'list' } : {});
  }

  // Atalhos: A aprova a pauta do cartão em foco; N abre a tela de ideias.
  const approveFocused = () => {
    const element = document.activeElement?.closest<HTMLElement>('[data-production-id]');
    const production = rows.find((row) => row.id === element?.dataset.productionId);
    if (production?.status === 'IDEA') runAction('approve-idea', production);
  };
  useHotkey(['a', 'A'], approveFocused);
  useHotkey(['n', 'N'], () => {
    void navigate(`/p/${slug}/ideas`);
  });

  if (projects.isError) return <QueryError message={t('pipeline.loadError')} />;
  if (productions.isError) {
    return (
      <QueryError message={t('pipeline.loadError')} onRetry={() => void productions.refetch()} />
    );
  }

  if (projects.isPending || (projectId !== '' && productions.isPending)) {
    return (
      <section className="space-y-4 p-4">
        <h1 className="text-2xl font-semibold">{t('pipeline.title')}</h1>
        <Skeleton rows={5} label={t('pipeline.loading')} />
      </section>
    );
  }

  const selectedRows = rows.filter((row) => selectedIds.has(row.id));
  const busy = act.isPending || bulk.isPending;

  return (
    <section className="space-y-4 p-4">
      <header className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">{t('pipeline.title')}</h1>
        <div role="group" aria-label={t('pipeline.view.label')} className="flex gap-1">
          <button
            type="button"
            aria-pressed={view === 'kanban'}
            className={view === 'kanban' ? 'bg-surface-2 font-semibold' : 'text-muted'}
            onClick={() => {
              setView('kanban');
            }}
          >
            {t('pipeline.view.kanban')}
          </button>
          <button
            type="button"
            aria-pressed={view === 'list'}
            className={view === 'list' ? 'bg-surface-2 font-semibold' : 'text-muted'}
            onClick={() => {
              setView('list');
            }}
          >
            {t('pipeline.view.list')}
          </button>
        </div>
      </header>
      {failure ? (
        <p role="alert" className="text-danger-fg">
          {failure}
        </p>
      ) : null}
      {rows.length === 0 ? (
        <EmptyState
          title={t('pipeline.empty.title')}
          description={t('pipeline.empty.description')}
          action={{
            label: t('pipeline.empty.action'),
            onClick: () => {
              void navigate(`/p/${slug}/ideas`);
            },
          }}
        />
      ) : view === 'kanban' ? (
        <KanbanBoard
          productions={rows}
          slug={slug}
          jobsByProduction={jobsByProduction}
          busy={busy}
          transitions={transitions}
          onAction={runAction}
          onRejected={(reason) => {
            setFailure(reason);
          }}
          onMove={(production, event) => {
            runBulk([production.id], event);
          }}
        />
      ) : (
        <ListView
          productions={rows}
          selected={selectedIds}
          onToggle={(id) => {
            setSelectedIds((prev) => {
              const next = new Set(prev);
              if (next.has(id)) next.delete(id);
              else next.add(id);
              return next;
            });
          }}
          onToggleAll={(ids) => {
            setSelectedIds((prev) => (ids.every((id) => prev.has(id)) ? new Set() : new Set(ids)));
          }}
          onOpen={(production) => {
            void navigate(`/p/${slug}/production/${production.id}`);
          }}
        />
      )}
      <BulkBar
        selected={selectedRows}
        transitions={transitions}
        busy={busy}
        onRun={(event) => {
          runBulk([...selectedIds], event);
        }}
        onClear={() => {
          setSelectedIds(new Set());
        }}
      />
    </section>
  );
}

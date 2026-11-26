import { useState } from 'react';
import type { FormEvent, KeyboardEvent } from 'react';
import { useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { JOB_RULE, useEventStream } from '@/hooks/useEventStream';
import type { InvalidationRule } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

import { JobProgress } from '../queue/JobProgress';

const IDEAS_PATH = '/api/v1/projects/{project_id}/ideas';
const MIN_TITLE = 5;

/** Ao chegar `idea.updated`, a lista de ideias e a fila (progresso do job) são atualizadas. */
const IDEA_RULES: readonly InvalidationRule[] = [
  JOB_RULE,
  { event: 'idea.updated', queryKey: ['get', IDEAS_PATH] },
];

type IdeaRow = {
  id: string;
  title: string;
  angle: string;
  keywords: string[];
  score: string | null;
  status: string;
};

/** Tela Ideias (UI-UX §Ideias, rota /p/:slug/ideas): gerar, aprovar, rejeitar e criar manualmente. */
export default function IdeasPage() {
  useEventStream(undefined, IDEA_RULES);
  const { slug = '' } = useParams();
  const queryClient = useQueryClient();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';

  const ideas = api.useQuery(
    'get',
    IDEAS_PATH,
    { params: { path: { project_id: projectId }, query: { limit: 50 } } },
    { enabled: projectId !== '' },
  );
  const jobs = api.useQuery('get', '/api/v1/jobs', { params: { query: { limit: 50 } } });
  const generate = api.useMutation('post', `${IDEAS_PATH}/actions/generate`);
  const approve = api.useMutation('post', `${IDEAS_PATH}/{idea_id}/actions/approve`);
  const reject = api.useMutation('post', `${IDEAS_PATH}/{idea_id}/actions/reject`);
  const createManual = api.useMutation('post', IDEAS_PATH);

  const [jobId, setJobId] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [draftError, setDraftError] = useState<string | null>(null);
  const rows = (ideas.data?.items ?? []) as IdeaRow[];
  // Job de geração em andamento (o SSE atualiza a lista de jobs e este valor).
  // Só `queued`/`leased` contam: job `failed`, `dead` ou `cancelled` não pode travar o botão.
  const runningJob = (jobs.data?.items ?? []).find(
    (job) => job.id === jobId && (job.status === 'queued' || job.status === 'leased'),
  ) as { progress: number | null; progress_message: string | null } | undefined;
  const jobRunning = runningJob !== undefined;

  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ['get', IDEAS_PATH] });
  }

  function startGeneration() {
    generate.mutate(
      { params: { path: { project_id: projectId } }, body: { count: 5 } },
      {
        onSuccess: (data) => {
          setJobId(data.job_id);
        },
      },
    );
  }

  function decide(ideaId: string, action: 'approve' | 'reject') {
    const mutation = action === 'approve' ? approve : reject;
    mutation.mutate(
      { params: { path: { project_id: projectId, idea_id: ideaId } } },
      { onSuccess: refresh },
    );
  }

  function submitManual(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (draft.trim().length < MIN_TITLE) {
      setDraftError(t('ideas.manual.error'));
      return;
    }
    setDraftError(null);
    createManual.mutate(
      {
        params: { path: { project_id: projectId } },
        body: { title: draft.trim(), angle: '', rationale: '' },
      },
      {
        onSuccess: () => {
          setDraft('');
          refresh();
        },
      },
    );
  }

  function onRowKey(event: KeyboardEvent<HTMLTableRowElement>, row: IdeaRow) {
    if (event.key.toLowerCase() === 'a' && row.status === 'new') {
      event.preventDefault();
      decide(row.id, 'approve');
    }
  }

  const actionError = generate.error ?? approve.error ?? reject.error ?? createManual.error ?? null;

  if (projects.isError) return <QueryError message={t('ideas.loadError')} />;
  if (ideas.isError) {
    return <QueryError message={t('ideas.loadError')} onRetry={() => void ideas.refetch()} />;
  }

  return (
    <section className="space-y-6 p-4">
      <header className="flex flex-wrap items-center gap-3">
        <h1 className="text-2xl font-semibold">{t('ideas.title')}</h1>
        <button
          type="button"
          onClick={startGeneration}
          disabled={!projectId || generate.isPending || jobRunning}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-on-accent disabled:opacity-50"
        >
          {t('ideas.generate')}
        </button>
      </header>

      {actionError ? (
        <p role="alert" className="text-danger-fg">
          {problemMessage(actionError) ?? t('problem.generic')}
        </p>
      ) : null}

      {runningJob ? (
        <div className="space-y-1">
          <p>{t('ideas.generating')}</p>
          <JobProgress value={runningJob.progress} message={runningJob.progress_message} />
        </div>
      ) : null}

      {rows.length === 0 && !ideas.isLoading ? (
        <EmptyState
          title={t('ideas.empty.title')}
          description={t('ideas.empty.description')}
          action={{ label: t('ideas.generate'), onClick: startGeneration }}
        />
      ) : (
        <table className="w-full text-left">
          <caption className="sr-only">{t('ideas.title')}</caption>
          <thead>
            <tr>
              <th scope="col">{t('ideas.column.title')}</th>
              <th scope="col">{t('ideas.column.angle')}</th>
              <th scope="col">{t('ideas.column.keywords')}</th>
              <th scope="col">{t('ideas.column.score')}</th>
              <th scope="col">{t('ideas.column.status')}</th>
              <th scope="col">{t('ideas.column.actions')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr
                key={row.id}
                tabIndex={0}
                onKeyDown={(event) => {
                  onRowKey(event, row);
                }}
                className="border-t border-border focus-visible:outline focus-visible:outline-2"
              >
                <td>{row.title}</td>
                <td>{row.angle}</td>
                <td>{row.keywords.join(', ')}</td>
                <td>{row.score ?? '—'}</td>
                <td>{t(`ideas.status.${row.status}`)}</td>
                <td className="space-x-2">
                  {row.status === 'new' ? (
                    <>
                      <button
                        type="button"
                        onClick={() => {
                          decide(row.id, 'approve');
                        }}
                      >
                        {t('ideas.approve')}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          decide(row.id, 'reject');
                        }}
                      >
                        {t('ideas.reject')}
                      </button>
                    </>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <form onSubmit={submitManual} className="space-y-2" noValidate>
        <label htmlFor="manual-idea" className="block font-medium">
          {t('ideas.manual.label')}
        </label>
        <div className="flex gap-2">
          <input
            id="manual-idea"
            value={draft}
            onChange={(event) => {
              setDraft(event.target.value);
            }}
            aria-invalid={draftError !== null}
            aria-describedby={draftError ? 'manual-idea-error' : undefined}
            className="flex-1 rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2"
          />
          <button type="submit" className="rounded-[var(--radius-control)] px-4 py-2">
            {t('ideas.manual.submit')}
          </button>
        </div>
        {draftError ? (
          <p id="manual-idea-error" role="alert" className="text-danger-fg">
            {draftError}
          </p>
        ) : null}
      </form>
    </section>
  );
}

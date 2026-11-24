import { useMemo, useState } from 'react';
import type { FormEvent } from 'react';
import { useParams } from 'react-router-dom';
import { useQueryClient } from '@tanstack/react-query';

import { api } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { JOB_RULE, useEventStream } from '@/hooks/useEventStream';
import type { InvalidationRule } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

import { JobProgress } from '../queue/JobProgress';

const KEYWORDS_PATH = '/api/v1/projects/{project_id}/strategy/keywords';
const SEARCH_PATH = `${KEYWORDS_PATH}/actions/search`;
const CREATE_IDEA_PATH = `${KEYWORDS_PATH}/actions/create-idea`;
const MIN_SEED = 2;
const MAX_SEED = 120;

/** Ao chegar `strategy.updated`, o relatório é relido; a fila mostra o progresso do job. */
const KEYWORD_RULES: readonly InvalidationRule[] = [
  JOB_RULE,
  { event: 'strategy.updated', queryKey: ['get', KEYWORDS_PATH] },
];

type SortKey = 'term' | 'score' | 'popularity';

interface KeywordRow {
  term: string;
  score: number;
  sources: string[];
  popularity: number | null;
  in_titles: boolean;
}

/** Aba Palavras-chave (F4-T04, rota /p/:slug/strategy): pesquisar, ordenar e criar ideias. */
export default function KeywordsTab() {
  useEventStream(undefined, KEYWORD_RULES);
  const { slug = '' } = useParams();
  const queryClient = useQueryClient();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const project = projects.data?.items.find((item) => item.slug === slug);
  const projectId = project?.id ?? '';

  const report = api.useQuery(
    'get',
    KEYWORDS_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const jobs = api.useQuery('get', '/api/v1/jobs', { params: { query: { limit: 50 } } });
  const search = api.useMutation('post', SEARCH_PATH);
  const createIdea = api.useMutation('post', CREATE_IDEA_PATH);

  const [seed, setSeed] = useState('');
  const [seedError, setSeedError] = useState<string | null>(null);
  const [jobId, setJobId] = useState<string | null>(null);
  const [sortKey, setSortKey] = useState<SortKey>('score');
  const [sortDesc, setSortDesc] = useState(true);
  const [createdTerm, setCreatedTerm] = useState<string | null>(null);

  // Job de pesquisa em andamento (o SSE atualiza a lista de jobs). Job terminal não trava o botão.
  const runningJob = (jobs.data?.items ?? []).find(
    (job) => job.id === jobId && (job.status === 'queued' || job.status === 'leased'),
  ) as { progress: number | null; progress_message: string | null } | undefined;
  const jobRunning = runningJob !== undefined;

  const data = report.data;
  const rows = useMemo<KeywordRow[]>(() => {
    const items = (data?.items ?? []) as KeywordRow[];
    const sorted = [...items].sort((left, right) => {
      if (sortKey === 'term') return left.term.localeCompare(right.term, 'pt-BR');
      const leftValue = sortKey === 'score' ? left.score : (left.popularity ?? -1);
      const rightValue = sortKey === 'score' ? right.score : (right.popularity ?? -1);
      return leftValue - rightValue;
    });
    return sortDesc ? sorted.reverse() : sorted;
  }, [data, sortKey, sortDesc]);

  function sortBy(key: SortKey) {
    if (key === sortKey) {
      setSortDesc(!sortDesc);
    } else {
      setSortKey(key);
      setSortDesc(key !== 'term');
    }
  }

  function startSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = seed.trim().replace(/\s+/g, ' ');
    if (trimmed.length < MIN_SEED || trimmed.length > MAX_SEED) {
      setSeedError(t('strategy.keywords.seedHint'));
      return;
    }
    setSeedError(null);
    search.mutate(
      { params: { path: { project_id: projectId } }, body: { seed: trimmed } },
      {
        onSuccess: (result) => {
          setJobId(result.job_id);
        },
      },
    );
  }

  function createFromRow(term: string) {
    createIdea.mutate(
      { params: { path: { project_id: projectId } }, body: { term } },
      {
        onSuccess: () => {
          setCreatedTerm(term);
          void queryClient.invalidateQueries({
            queryKey: ['get', '/api/v1/projects/{project_id}/ideas'],
          });
        },
      },
    );
  }

  const actionError = search.error ?? createIdea.error ?? null;

  if (projects.isError) return <QueryError message={t('strategy.keywords.loadError')} />;
  if (report.isError) {
    return (
      <QueryError
        message={t('strategy.keywords.loadError')}
        onRetry={() => void report.refetch()}
      />
    );
  }

  const sortLabel = (key: SortKey, label: string) => {
    const active = sortKey === key;
    return (
      <button
        type="button"
        onClick={() => {
          sortBy(key);
        }}
        className="font-medium"
        aria-label={label}
      >
        {label}
        {active ? (sortDesc ? ' ↓' : ' ↑') : ''}
      </button>
    );
  };
  const ariaSort = (key: SortKey): 'ascending' | 'descending' | 'none' =>
    sortKey === key ? (sortDesc ? 'descending' : 'ascending') : 'none';

  return (
    <section className="space-y-6 p-4">
      <header className="space-y-1">
        <h1 className="text-2xl font-semibold">{t('strategy.keywords.title')}</h1>
        <p className="text-sm text-muted">
          {data?.youtube_suggest
            ? t('strategy.keywords.youtubeOn')
            : t('strategy.keywords.youtubeOff')}
        </p>
      </header>

      <form onSubmit={startSearch} className="space-y-2" noValidate>
        <label htmlFor="keyword-seed" className="block font-medium">
          {t('strategy.keywords.seed')}
        </label>
        <div className="flex flex-wrap gap-2">
          <input
            id="keyword-seed"
            value={seed}
            onChange={(event) => {
              setSeed(event.target.value);
            }}
            aria-invalid={seedError !== null}
            aria-describedby={seedError ? 'keyword-seed-error' : undefined}
            className="w-full min-w-0 flex-1 rounded-[var(--radius-control)] border border-border bg-surface px-3 py-2 sm:w-auto"
          />
          <button
            type="submit"
            disabled={!projectId || search.isPending || jobRunning}
            className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-on-accent disabled:opacity-50"
          >
            {t('strategy.keywords.search')}
          </button>
        </div>
        {seedError ? (
          <p id="keyword-seed-error" role="alert" className="text-sm text-danger-fg">
            {seedError}
          </p>
        ) : null}
      </form>

      {actionError ? (
        <p role="alert" className="text-danger-fg">
          {problemMessage(actionError) ?? t('problem.generic')}
        </p>
      ) : null}

      {runningJob ? (
        <div className="space-y-1">
          <p>{t('strategy.keywords.searching')}</p>
          <JobProgress value={runningJob.progress} message={runningJob.progress_message} />
        </div>
      ) : null}

      {data?.warnings.map((warning) => (
        <p key={warning} className="text-sm text-muted">
          {t(`strategy.keywords.warning.${warning}`)}
        </p>
      ))}

      {createdTerm ? (
        <p role="status" className="text-sm">
          {t('strategy.keywords.ideaCreated')}
        </p>
      ) : null}

      {rows.length === 0 && !report.isLoading ? (
        <div className="space-y-1">
          <h2 className="font-medium">{t('strategy.keywords.empty.title')}</h2>
          <p className="text-sm text-muted">{t('strategy.keywords.empty.description')}</p>
        </div>
      ) : (
        <table className="w-full text-left">
          <caption className="sr-only">{t('strategy.keywords.title')}</caption>
          <thead>
            <tr>
              <th scope="col" aria-sort={ariaSort('term')}>
                {sortLabel('term', t('strategy.keywords.column.term'))}
              </th>
              <th scope="col" aria-sort={ariaSort('score')}>
                {sortLabel('score', t('strategy.keywords.column.score'))}
              </th>
              <th scope="col" aria-sort={ariaSort('popularity')}>
                {sortLabel('popularity', t('strategy.keywords.column.popularity'))}
              </th>
              <th scope="col">{t('strategy.keywords.column.sources')}</th>
              <th scope="col">{t('strategy.keywords.column.actions')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.term} className="border-t border-border">
                <td>
                  {row.term}
                  {row.in_titles ? (
                    <span className="ml-2 text-xs text-muted">
                      {t('strategy.keywords.inTitles')}
                    </span>
                  ) : null}
                </td>
                <td>{row.score.toFixed(2)}</td>
                <td>
                  {row.popularity === null
                    ? t('strategy.keywords.noPopularity')
                    : row.popularity.toFixed(2)}
                </td>
                <td>
                  {row.sources.map((source) => t(`strategy.keywords.source.${source}`)).join(', ')}
                </td>
                <td>
                  <button
                    type="button"
                    onClick={() => {
                      createFromRow(row.term);
                    }}
                    disabled={createIdea.isPending}
                    aria-label={`${t('strategy.keywords.createIdea')}: ${row.term}`}
                  >
                    {t('strategy.keywords.createIdea')}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

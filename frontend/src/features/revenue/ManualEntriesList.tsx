// Lista dos lançamentos manuais de receita (F4-T21, passo 3): editar e excluir. Só os manuais
// aparecem com ações; os importados (API e CSV do Studio) o backend recusa com 409.
import { useInfiniteQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, fetchClient } from '@/api/client';
import type { components } from '@/api/schema';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { QueryError } from '@/components/QueryError';
import { Skeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toaster';
import { t } from '@/lib/i18n';
import { ProblemError, throwIfProblem } from '@/lib/problem';

import { streamLabel } from './labels';
import { formatUsd } from './money';

const ENTRIES_PATH = '/api/v1/projects/{project_id}/revenue/entries';
const ENTRY_PATH = '/api/v1/projects/{project_id}/revenue/entries/{entry_id}';
const LINKS_PATH = '/api/v1/projects/{project_id}/monetization/links';
const PUBLICATIONS_PATH = '/api/v1/projects/{project_id}/publications';
const PAGE_SIZE = 50;

type EntryOut = components['schemas']['EntryOut'];

const DATE_FORMAT = new Intl.DateTimeFormat('pt-BR', { dateStyle: 'medium', timeZone: 'UTC' });

/** Causa do erro do servidor: o `detail` do problem+json, senão o título, senão o texto genérico. */
function failureCause(error: unknown): string {
  const problem = (error instanceof ProblemError ? error.problem : error) as {
    detail?: unknown;
    title?: unknown;
  } | null;
  if (typeof problem?.detail === 'string' && problem.detail) return problem.detail;
  if (typeof problem?.title === 'string' && problem.title) return problem.title;
  return t('problem.generic');
}

/** Valor na moeda original do lançamento, como `R$ 250,00` ou `US$ 10,00`. */
function formatOriginal(entry: EntryOut): string {
  try {
    return new Intl.NumberFormat('pt-BR', { style: 'currency', currency: entry.currency }).format(
      Number(entry.amount),
    );
  } catch {
    return `${entry.currency} ${entry.amount}`;
  }
}

export function ManualEntriesList({
  projectId,
  onEdit,
  onDeleted,
}: {
  projectId: string;
  onEdit: (entry: EntryOut) => void;
  /** Depois de excluir: o painel refaz as consultas dele e da Visão Geral. */
  onDeleted: () => void;
}) {
  const toast = useToast();
  const queryClient = useQueryClient();
  const remove = api.useMutation('delete', ENTRY_PATH);
  const [target, setTarget] = useState<EntryOut | null>(null);
  const [failure, setFailure] = useState<string | null>(null);
  const query = { source: 'manual', limit: PAGE_SIZE };
  const entries = useInfiniteQuery({
    // Mesmo formato de chave do cliente gerado: a invalidação por prefixo casa.
    queryKey: ['get', ENTRIES_PATH, { params: { path: { project_id: projectId }, query } }],
    initialPageParam: null as string | null,
    queryFn: async ({ pageParam, signal }) => {
      const { data, error } = await fetchClient.GET(ENTRIES_PATH, {
        params: {
          path: { project_id: projectId },
          query: pageParam ? { ...query, cursor: pageParam } : query,
        },
        signal,
      });
      throwIfProblem(error);
      if (!data) throw new ProblemError(null);
      return data;
    },
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    enabled: projectId !== '',
  });
  const links = api.useQuery(
    'get',
    LINKS_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const publications = api.useQuery(
    'get',
    PUBLICATIONS_PATH,
    { params: { path: { project_id: projectId }, query: { limit: 200 } } },
    { enabled: projectId !== '' },
  );
  const linkNames = new Map((links.data ?? []).map((link) => [link.id, link.name]));
  const videoTitles = new Map(
    (publications.data?.items ?? []).map((item) => [item.id, item.title]),
  );
  const rows = entries.data?.pages.flatMap((page) => page.items) ?? [];

  function confirmDelete() {
    if (target === null) return;
    const entry = target;
    setFailure(null);
    remove.mutate(
      { params: { path: { project_id: projectId, entry_id: entry.id } } },
      {
        onSuccess: () => {
          setTarget(null);
          toast.show(t('revenue.manual.deleted'), 'success');
          void queryClient.invalidateQueries({ queryKey: ['get', ENTRIES_PATH] });
          onDeleted();
        },
        onError: (error) => {
          setTarget(null);
          setFailure(failureCause(error));
        },
      },
    );
  }

  return (
    <section aria-labelledby="manual-entries-title" className="flex flex-col gap-2">
      <h2 id="manual-entries-title" className="text-lg font-medium text-text">
        {t('revenue.manual.title')}
      </h2>
      {failure !== null ? (
        <p role="alert" className="text-sm text-danger-fg">
          {`${t('revenue.manual.deleteFailed')} ${failure}`}
        </p>
      ) : null}
      {entries.isPending ? (
        <Skeleton rows={2} label={t('revenue.manual.loading')} />
      ) : entries.isError ? (
        <QueryError
          message={t('revenue.manual.error')}
          onRetry={() => {
            void entries.refetch();
          }}
        />
      ) : rows.length === 0 ? (
        <p className="text-sm text-muted">{t('revenue.manual.empty')}</p>
      ) : (
        <>
          <ul className="flex flex-col divide-y divide-border rounded-[var(--radius-card)] border border-border bg-surface">
            {rows.map((entry) => {
              const linkName = entry.monetization_link_id
                ? linkNames.get(entry.monetization_link_id)
                : undefined;
              const videoTitle = entry.publication_id
                ? videoTitles.get(entry.publication_id)
                : undefined;
              return (
                <li
                  key={entry.id}
                  className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm"
                >
                  <div className="flex min-w-0 flex-col gap-0.5">
                    <span className="font-medium tabular-nums text-text">
                      {formatOriginal(entry)}
                      {entry.currency !== 'USD' && entry.amount_usd !== null ? (
                        <span className="ml-2 font-normal text-muted">
                          {`≈ ${formatUsd(entry.amount_usd)}`}
                        </span>
                      ) : null}
                    </span>
                    <span className="text-muted">
                      {`${DATE_FORMAT.format(new Date(`${entry.occurred_on}T00:00:00Z`))} · ${streamLabel(entry.stream)}`}
                    </span>
                    {linkName !== undefined ? (
                      <span className="text-muted">
                        {t('revenue.manual.link').replace('{name}', linkName)}
                      </span>
                    ) : null}
                    {videoTitle !== undefined ? (
                      <span className="text-muted">
                        {t('revenue.manual.video').replace('{title}', videoTitle)}
                      </span>
                    ) : null}
                  </div>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      onClick={() => {
                        onEdit(entry);
                      }}
                      className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-sm text-text"
                    >
                      {t('revenue.manual.edit')}
                      <span className="sr-only">{` ${formatOriginal(entry)}, ${entry.occurred_on}`}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setFailure(null);
                        setTarget(entry);
                      }}
                      className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-sm text-danger-fg"
                    >
                      {t('revenue.manual.delete')}
                      <span className="sr-only">{` ${formatOriginal(entry)}, ${entry.occurred_on}`}</span>
                    </button>
                  </div>
                </li>
              );
            })}
          </ul>
          {entries.hasNextPage ? (
            <button
              type="button"
              onClick={() => {
                void entries.fetchNextPage();
              }}
              disabled={entries.isFetchingNextPage}
              className="self-start rounded-[var(--radius-control)] border border-border px-3 py-1 text-sm text-text disabled:opacity-50"
            >
              {t('revenue.manual.loadMore')}
            </button>
          ) : null}
        </>
      )}
      <ConfirmDialog
        open={target !== null}
        title={t('revenue.manual.deleteTitle')}
        description={
          target === null
            ? ''
            : t('revenue.manual.deleteDescription')
                .replace('{amount}', formatOriginal(target))
                .replace('{date}', DATE_FORMAT.format(new Date(`${target.occurred_on}T00:00:00Z`)))
        }
        confirmLabel={t('revenue.manual.delete')}
        confirmDisabled={remove.isPending}
        danger
        onConfirm={confirmDelete}
        onCancel={() => {
          setTarget(null);
        }}
      />
    </section>
  );
}

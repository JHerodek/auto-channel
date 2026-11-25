// Painel "Insights da IA" (F4-T03): insights de retenção com "Aplicar ao prompt" e "Desfazer".
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { QueryError } from '@/components/QueryError';
import { useToast } from '@/components/Toaster';
import { fill } from '@/lib/format';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

import { LoadingBlock } from '../charts/LoadingBlock';

export const INSIGHTS_PATH = '/api/v1/projects/{project_id}/insights';
const APPLY_PATH = `${INSIGHTS_PATH}/{insight_id}/actions/apply`;
const REVERT_PATH = `${INSIGHTS_PATH}/{insight_id}/actions/revert`;

type Insight = components['schemas']['InsightOut'];

interface InsightsPanelProps {
  projectId: string;
}

export function InsightsPanel({ projectId }: InsightsPanelProps) {
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<Insight | null>(null);
  const [failure, setFailure] = useState<{ finding: string; cause: string | null } | null>(null);
  const toast = useToast();
  const insights = api.useQuery(
    'get',
    INSIGHTS_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const apply = api.useMutation('post', APPLY_PATH);
  const revert = api.useMutation('post', REVERT_PATH);

  const busy = apply.isPending || revert.isPending;

  /** Aplicar/desfazer muda o prompt do roteiro: refaz os insights e qualquer consulta de prompt. */
  function refresh() {
    void queryClient.invalidateQueries({ queryKey: ['get', INSIGHTS_PATH] });
    void queryClient.invalidateQueries({
      predicate: (query) => JSON.stringify(query.queryKey).includes('prompt'),
    });
  }

  function fail(insight: Insight, error: unknown) {
    setFailure({ finding: insight.finding, cause: problemMessage(error) });
  }

  function confirmApply() {
    if (pending === null) return;
    const insight = pending;
    apply.mutate(
      { params: { path: { project_id: projectId, insight_id: pending.id } } },
      {
        onSuccess: () => {
          setPending(null);
          setFailure(null);
          refresh();
          toast.show(t('insights.applied.toast'), 'success');
        },
        onError: (error) => {
          setPending(null);
          fail(insight, error);
        },
      },
    );
  }

  function undo(insight: Insight) {
    revert.mutate(
      { params: { path: { project_id: projectId, insight_id: insight.id } } },
      {
        onSuccess: () => {
          setFailure(null);
          refresh();
          toast.show(t('insights.reverted.toast'), 'success');
        },
        onError: (error) => {
          fail(insight, error);
        },
      },
    );
  }

  const rows = insights.data ?? [];
  let body;
  if (insights.isPending) {
    body = <LoadingBlock className="h-24" label={t('insights.loading')} />;
  } else if (insights.isError) {
    body = (
      <QueryError message={t('insights.load.failed')} onRetry={() => void insights.refetch()} />
    );
  } else if (rows.length === 0) {
    body = (
      <EmptyState title={t('insights.empty.title')} description={t('insights.empty.description')} />
    );
  } else {
    body = (
      <ul className="flex flex-col gap-4">
        {rows.map((insight) => (
          <li
            key={insight.id}
            className="flex flex-col gap-2 rounded-[var(--radius-card)] border border-border bg-surface p-4"
          >
            <div className="flex flex-wrap items-start justify-between gap-2">
              <h3 className="font-semibold text-text">{insight.finding}</h3>
              {insight.applied ? (
                <span className="rounded-full border border-border px-2 py-0.5 text-sm text-text">
                  {t('insights.applied')}
                </span>
              ) : null}
            </div>
            <p className="text-sm text-muted">
              <span className="font-medium text-text">{t('insights.evidence')}: </span>
              {insight.evidence.join('; ')}
            </p>
            <p className="text-sm text-muted">
              <span className="font-medium text-text">{t('insights.recommendation')}: </span>
              {insight.recommendation}
            </p>
            <div>
              {insight.applied ? (
                <button
                  type="button"
                  aria-label={`${t('insights.revert')}: ${insight.finding}`}
                  disabled={busy}
                  className="rounded-md border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
                  onClick={() => {
                    undo(insight);
                  }}
                >
                  {t('insights.revert')}
                </button>
              ) : (
                <button
                  type="button"
                  aria-label={`${t('insights.apply')}: ${insight.finding}`}
                  disabled={busy}
                  className="rounded-md border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
                  onClick={() => {
                    setPending(insight);
                  }}
                >
                  {t('insights.apply')}
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
    );
  }

  return (
    <section className="flex flex-col gap-4" aria-labelledby="insights-title">
      <h2 id="insights-title" className="text-lg font-semibold text-text">
        {t('insights.title')}
      </h2>
      {failure ? (
        <p role="alert" className="text-sm text-danger-fg">
          {fill(t('insights.action.failedFor'), { finding: failure.finding })}
          {failure.cause ? ` ${failure.cause}` : ''}
        </p>
      ) : null}
      {body}

      <ConfirmDialog
        open={pending !== null}
        title={t('insights.confirm.title')}
        description={
          pending ? (
            <>
              <p>{t('insights.confirm.description')}</p>
              <blockquote className="mt-3 rounded-md border border-border p-3 text-text">
                {pending.prompt_instruction}
              </blockquote>
            </>
          ) : (
            ''
          )
        }
        confirmLabel={t('insights.confirm.action')}
        onConfirm={confirmApply}
        onCancel={() => {
          setPending(null);
        }}
      />
    </section>
  );
}

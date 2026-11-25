// Aba Ganchos e CTAs (F4-T06, rota /p/:slug/strategy/hooks): desempenho por tipo de gancho,
// melhores exemplos reais e "Usar como diretriz" (reaproveita apply_insight, F4-T03).
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useParams } from 'react-router-dom';

import { api } from '@/api/client';
import type { components } from '@/api/schema';
import { QueryError } from '@/components/QueryError';
import { useToast } from '@/components/Toaster';
import { fill } from '@/lib/format';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

import { LoadingBlock } from '../charts/LoadingBlock';
import { useProjectBySlug } from '../charts/useProjectBySlug';
import { INSIGHTS_PATH } from '../analytics/InsightsPanel';

const HOOKS_PATH = '/api/v1/projects/{project_id}/strategy/hooks';
const APPLY_PATH = `${HOOKS_PATH}/actions/apply-directive`;

type HooksReport = components['schemas']['HooksOut'];
type HookType = components['schemas']['HookTypeOut']['hook_type'];

const PERCENT = new Intl.NumberFormat('pt-BR', { style: 'percent', maximumFractionDigits: 1 });

export function formatPercent(value: number | null): string {
  return value === null ? t('strategy.hooks.noValue') : PERCENT.format(value);
}

export default function HooksTab() {
  const { slug = '' } = useParams();
  const queryClient = useQueryClient();
  const toast = useToast();
  const { projects, projectId, notFound } = useProjectBySlug(slug);

  const query = api.useQuery(
    'get',
    HOOKS_PATH,
    { params: { path: { project_id: projectId } } },
    { enabled: projectId !== '' },
  );
  const apply = api.useMutation('post', APPLY_PATH);
  const [applyFailure, setApplyFailure] = useState<{
    type: HookType;
    cause: string | null;
  } | null>(null);

  if (projects.isError) {
    return (
      <QueryError
        message={t('strategy.hooks.error')}
        onRetry={() => {
          void projects.refetch();
        }}
      />
    );
  }
  if (notFound) {
    return (
      <p role="status" className="text-sm text-muted">
        {t('strategy.posting.projectNotFound')}
      </p>
    );
  }
  if (query.isError) {
    return (
      <QueryError
        message={t('strategy.hooks.error')}
        onRetry={() => {
          void query.refetch();
        }}
      />
    );
  }
  if (!query.data) return <LoadingBlock className="h-40" label={t('strategy.hooks.loading')} />;

  const data: HooksReport = query.data;

  function applyDirective(hookType: HookType) {
    setApplyFailure(null);
    apply.mutate(
      { params: { path: { project_id: projectId } }, body: { hook_type: hookType } },
      {
        onSuccess: () => {
          // A diretriz vira um insight aplicado e uma nova versão do prompt do roteiro.
          void queryClient.invalidateQueries({ queryKey: ['get', INSIGHTS_PATH] });
          void queryClient.invalidateQueries({
            predicate: (item) => JSON.stringify(item.queryKey).includes('prompt'),
          });
          toast.show(
            fill(t('strategy.hooks.applied'), {
              type: t(`strategy.hooks.type.${hookType}`).toLowerCase(),
            }),
            'success',
          );
        },
        onError: (error) => {
          setApplyFailure({ type: hookType, cause: problemMessage(error) });
        },
      },
    );
  }

  return (
    <section
      aria-labelledby="hooks-title"
      className="flex flex-col gap-4 rounded-[var(--radius-card)] border border-border bg-surface p-4"
    >
      <h2 id="hooks-title" className="text-lg font-medium text-text">
        {t('strategy.hooks.title')}
      </h2>
      <p className="text-sm text-muted">
        {fill(t('strategy.hooks.intro'), { min: data.min_samples })}
      </p>

      {data.sample_size === 0 ? (
        <p className="text-sm text-muted">{t('strategy.hooks.empty')}</p>
      ) : null}

      <div className="overflow-x-auto">
        <table className="w-full text-left text-sm">
          <thead className="text-muted">
            <tr>
              <th scope="col" className="py-2 pr-3 font-medium">
                {t('strategy.hooks.column.type')}
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                {t('strategy.hooks.column.count')}
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                {t('strategy.hooks.column.view')}
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                {t('strategy.hooks.column.retention')}
              </th>
              <th scope="col" className="py-2 pr-3 font-medium">
                {t('strategy.hooks.column.action')}
              </th>
            </tr>
          </thead>
          <tbody>
            {data.types.map((stat) => (
              <tr key={stat.hook_type} className="border-t border-border">
                <th scope="row" className="py-2 pr-3 font-medium text-text">
                  {t(`strategy.hooks.type.${stat.hook_type}`)}
                </th>
                <td className="py-2 pr-3 tabular-nums">{stat.sample_size}</td>
                <td className="py-2 pr-3 tabular-nums">
                  {stat.enough_data ? (
                    formatPercent(stat.mean_avg_view_pct)
                  ) : (
                    <span className="text-muted">
                      {fill(t('strategy.hooks.lowData'), {
                        count: stat.sample_size,
                        min: data.min_samples,
                      })}
                    </span>
                  )}
                </td>
                <td className="py-2 pr-3 tabular-nums">
                  {stat.enough_data
                    ? formatPercent(stat.mean_retention_15s)
                    : t('strategy.hooks.noValue')}
                </td>
                <td className="py-2 pr-3">
                  <button
                    type="button"
                    disabled={!stat.enough_data || apply.isPending}
                    aria-label={`${t('strategy.hooks.apply')}: ${t(`strategy.hooks.type.${stat.hook_type}`)}`}
                    title={stat.enough_data ? t('strategy.hooks.applyHint') : undefined}
                    onClick={() => {
                      applyDirective(stat.hook_type);
                    }}
                    className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-text hover:bg-surface-2 disabled:cursor-not-allowed disabled:opacity-50"
                  >
                    {t('strategy.hooks.apply')}
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {applyFailure ? (
        <p role="alert" className="text-sm text-danger-fg">
          {fill(t('strategy.hooks.applyErrorFor'), {
            type: t(`strategy.hooks.type.${applyFailure.type}`).toLowerCase(),
          })}
          {applyFailure.cause ? ` ${applyFailure.cause}` : ''}
        </p>
      ) : null}

      {data.examples.length > 0 ? (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-medium text-text">{t('strategy.hooks.examples.title')}</h3>
          <ul className="flex flex-col gap-2">
            {data.examples.map((example) => (
              <li
                key={example.text}
                className="flex flex-col gap-1 rounded-[var(--radius-control)] border border-border p-3"
              >
                <span className="text-sm text-text">“{example.text}”</span>
                <span className="text-xs text-muted">
                  {t(`strategy.hooks.type.${example.hook_type}`)} ·{' '}
                  {fill(t('strategy.hooks.examples.view'), {
                    percent: PERCENT.format(example.avg_view_pct),
                  })}
                </span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}

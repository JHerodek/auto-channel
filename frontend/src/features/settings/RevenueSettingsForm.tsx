import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, fetchClient } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { normalizeAmount, parseAmount, rateToInput } from '@/features/revenue/money';
import type { DisplayCurrency } from '@/features/revenue/money';
import { t } from '@/lib/i18n';
import { problemMessage, throwIfProblem } from '@/lib/problem';

import { resolvedValues } from './NamespaceForm';

const CONTROL =
  'w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1 disabled:opacity-60';

type RevenueBody = {
  display_currency: DisplayCurrency;
  default_fx_rate: string | null;
};

/** Taxa digitada (aceita vírgula pt-BR) para o texto do backend; `error` se inválida. */
function checkRate(raw: string): { rate: string | null; error?: string } {
  if (raw.trim() === '') return { rate: null };
  const parsed = parseAmount(raw);
  if ('problem' in parsed) {
    return {
      rate: null,
      error: t(
        parsed.problem === 'decimals'
          ? 'settings.revenue.rate.decimals'
          : 'settings.revenue.rate.invalid',
      ),
    };
  }
  const value = normalizeAmount(raw) ?? '';
  if (/^0+(\.0+)?$/.test(value)) return { rate: null, error: t('settings.revenue.rate.positive') };
  return { rate: value };
}

/**
 * Seção "Receita" das configurações do projeto (F4-T21): moeda de exibição e taxa de câmbio
 * informada pelo usuário (sem consulta a câmbio). Envia as duas chaves como sobrescrita do projeto.
 */
export function RevenueSettingsForm({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const query = api.useQuery('get', '/api/v1/projects/{project_id}/settings/{namespace}', {
    params: { path: { project_id: projectId, namespace: 'revenue' }, query: { resolved: true } },
  });
  const [currency, setCurrency] = useState<DisplayCurrency | null>(null);
  const [rate, setRate] = useState<string | null>(null);
  const [rateError, setRateError] = useState<string | undefined>();
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);

  const save = useMutation({
    mutationFn: async (body: RevenueBody) => {
      const { error } = await fetchClient.PUT(
        '/api/v1/projects/{project_id}/settings/{namespace}',
        { params: { path: { project_id: projectId, namespace: 'revenue' } }, body },
      );
      throwIfProblem(error);
      return body;
    },
    onSuccess: async (body) => {
      setFeedback({
        kind: 'ok',
        text:
          body.display_currency === 'BRL' && body.default_fx_rate === null
            ? t('settings.revenue.savedNoRate')
            : t('settings.saved'),
      });
      // O painel de Receita lê este namespace (useRevenueSettings): refaz a consulta.
      await queryClient.invalidateQueries({
        queryKey: ['get', '/api/v1/projects/{project_id}/settings/{namespace}'],
      });
    },
    onError: (error: unknown) => {
      setFeedback({ kind: 'error', text: problemMessage(error) ?? t('settings.saveError') });
    },
  });

  if (query.isPending) return <p className="text-sm text-muted">{t('app.loading')}</p>;
  if (query.isError) {
    return (
      <QueryError
        message={problemMessage(query.error) ?? t('settings.loadError')}
        onRetry={() => void query.refetch()}
      />
    );
  }
  const { values } = resolvedValues(query.data);
  const savedCurrency: DisplayCurrency = values.display_currency === 'BRL' ? 'BRL' : 'USD';
  const savedRate =
    typeof values.default_fx_rate === 'string' || typeof values.default_fx_rate === 'number'
      ? rateToInput(String(values.default_fx_rate))
      : '';
  const shownCurrency = currency ?? savedCurrency;
  const shownRate = rate ?? savedRate;

  function onSubmit() {
    setFeedback(null);
    const checked = checkRate(shownRate);
    setRateError(checked.error);
    if (checked.error) return;
    save.mutate({ display_currency: shownCurrency, default_fx_rate: checked.rate });
  }

  return (
    <form
      noValidate
      className="max-w-xl space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <h1 className="text-lg font-semibold">{t('settings.project.revenue')}</h1>
      <p className="text-sm text-muted">{t('settings.revenue.intro')}</p>
      <div className="space-y-1 text-sm">
        <label htmlFor="revenue-display_currency" className="block font-medium">
          {t('settings.revenue.currency')}
        </label>
        <select
          id="revenue-display_currency"
          value={shownCurrency}
          onChange={(event) => {
            setCurrency(event.target.value === 'BRL' ? 'BRL' : 'USD');
          }}
          className={CONTROL}
        >
          <option value="USD">{t('settings.revenue.currency.usd')}</option>
          <option value="BRL">{t('settings.revenue.currency.brl')}</option>
        </select>
      </div>
      <div className="space-y-1 text-sm">
        <label htmlFor="revenue-default_fx_rate" className="block font-medium">
          {t('settings.revenue.rate')}
        </label>
        <input
          id="revenue-default_fx_rate"
          type="text"
          inputMode="decimal"
          value={shownRate}
          placeholder={t('settings.revenue.rate.placeholder')}
          aria-invalid={rateError ? true : undefined}
          aria-describedby={`revenue-default_fx_rate-help${rateError ? ' revenue-default_fx_rate-error' : ''}`}
          onChange={(event) => {
            setRate(event.target.value);
            setRateError(undefined);
          }}
          className={CONTROL}
        />
        <p id="revenue-default_fx_rate-help" className="text-xs text-muted">
          {t('settings.revenue.rate.help')}
        </p>
        {rateError && (
          <p id="revenue-default_fx_rate-error" role="alert" className="text-xs text-danger-fg">
            {rateError}
          </p>
        )}
        {shownCurrency === 'BRL' && shownRate.trim() === '' && (
          <p role="status" className="text-xs text-warning-fg">
            {t('settings.revenue.rate.missingWarning')}
          </p>
        )}
      </div>
      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={save.isPending}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('settings.save')}
        </button>
        <p
          role={feedback?.kind === 'error' ? 'alert' : 'status'}
          aria-live="polite"
          className={`text-sm ${feedback?.kind === 'error' ? 'text-danger-fg' : 'text-muted'}`}
        >
          {feedback?.text}
        </p>
      </div>
    </form>
  );
}

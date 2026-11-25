// Moeda de exibição e taxa padrão da Receita (F4-T19): namespace `revenue` das Configurações,
// já resolvido (projeto sobre global sobre padrão). Enquanto carrega ou em erro: USD e sem taxa.
import { useMemo } from 'react';

import { api } from '@/api/client';

import { makeMoneyView, type DisplayCurrency, type MoneyView } from './money';

export interface RevenueSettingsValue {
  displayCurrency: DisplayCurrency;
  /** Quantas unidades de `displayCurrency` valem 1 USD, como texto decimal; `null` se não houver. */
  defaultFxRate: string | null;
  /** Valores de exibição prontos para as telas. */
  money: MoneyView;
}

function readCurrency(raw: unknown): DisplayCurrency {
  return raw === 'BRL' ? 'BRL' : 'USD';
}

function readRate(raw: unknown): string | null {
  if (typeof raw === 'number') return String(raw);
  return typeof raw === 'string' && raw.trim() !== '' ? raw.trim() : null;
}

export function useRevenueSettings(projectId: string): RevenueSettingsValue {
  const query = api.useQuery(
    'get',
    '/api/v1/projects/{project_id}/settings/{namespace}',
    {
      params: { path: { project_id: projectId, namespace: 'revenue' }, query: { resolved: true } },
    },
    { enabled: projectId !== '' },
  );
  const values = query.data !== undefined && 'values' in query.data ? query.data.values : undefined;
  const displayCurrency = readCurrency(values?.display_currency);
  const defaultFxRate = readRate(values?.default_fx_rate);
  return useMemo(
    () => ({
      displayCurrency,
      defaultFxRate,
      money: makeMoneyView(displayCurrency, defaultFxRate),
    }),
    [displayCurrency, defaultFxRate],
  );
}

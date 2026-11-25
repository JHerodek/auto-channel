import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { renderHook, waitFor } from '@testing-library/react';
import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { useRevenueSettings } from './useRevenueSettings';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

const urls: string[] = [];
function stub(values: Record<string, unknown> | 'error') {
  urls.length = 0;
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const url = new URL(urlOf(input), 'http://localhost');
      urls.push(`${url.pathname}${url.search}`);
      return Promise.resolve(
        values === 'error'
          ? json({ title: 'falhou' }, 500)
          : json({ namespace: 'revenue', values, origins: {} }),
      );
    }),
  );
}

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('useRevenueSettings', () => {
  it('sem configuração devolve USD e sem taxa', async () => {
    stub({ display_currency: 'USD', default_fx_rate: null });
    const { result } = renderHook(() => useRevenueSettings('p1'), { wrapper });
    await waitFor(() => {
      expect(urls).toHaveLength(1);
    });
    expect(urls[0]).toBe('/api/v1/projects/p1/settings/revenue?resolved=true');
    expect(result.current.displayCurrency).toBe('USD');
    expect(result.current.defaultFxRate).toBeNull();
  });

  it('com BRL e 5,2 devolve os valores e a visão convertida', async () => {
    stub({ display_currency: 'BRL', default_fx_rate: '5.2000' });
    const { result } = renderHook(() => useRevenueSettings('p1'), { wrapper });
    await waitFor(() => {
      expect(result.current.displayCurrency).toBe('BRL');
    });
    expect(result.current.defaultFxRate).toBe('5.2000');
    expect(result.current.money.format('10.00')).toMatch(/R\$\s52,00/);
  });

  it('em erro volta ao padrão', async () => {
    stub('error');
    const { result } = renderHook(() => useRevenueSettings('p1'), { wrapper });
    await waitFor(() => {
      expect(urls).toHaveLength(1);
    });
    expect(result.current.displayCurrency).toBe('USD');
    expect(result.current.defaultFxRate).toBeNull();
  });
});

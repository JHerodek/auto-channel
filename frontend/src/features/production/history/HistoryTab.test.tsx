import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { HistoryTab } from './HistoryTab';

const HISTORY = {
  items: [
    {
      at: '2026-11-20T10:00:00Z',
      kind: 'script',
      label: 'Roteiro v1',
      ref_id: 'v1',
      actor: 'system',
    },
    {
      at: '2026-11-21T10:00:00Z',
      kind: 'approval',
      label: 'Roteiro aprovado',
      ref_id: 'a1',
      actor: 'me',
    },
  ],
  next_cursor: null,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function installFetch(restored: string[]) {
  const fake = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    if (method === 'POST' && url.endsWith('/scripts/1/actions/restore')) {
      restored.push(url);
      return json({ id: 'v3', version: 3 });
    }
    if (url.endsWith('/history')) return json(HISTORY);
    if (url.endsWith('/scripts'))
      return json([{ id: 'v1', version: 1, model: 'm', created_at: '2026-11-20T10:00:00Z' }]);
    return json({ code: 'not_found' }, 404);
  });
  vi.stubGlobal('fetch', fake);
  return fake;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <HistoryTab projectId="p1" productionId="pr1" />
    </QueryClientProvider>,
  );
}

describe('HistoryTab', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('lista os eventos com tipo em texto', async () => {
    installFetch([]);
    renderTab();
    expect(await screen.findByText('Roteiro v1')).toBeInTheDocument();
    expect(within(screen.getByRole('list')).getByText('Aprovação')).toBeInTheDocument();
  });

  it('restaura uma versão de roteiro só depois de confirmar', async () => {
    const restored: string[] = [];
    installFetch(restored);
    renderTab();
    await userEvent.click(await screen.findByRole('button', { name: 'Restaurar' }));
    const dialog = await screen.findByRole('dialog');
    expect(restored).toEqual([]);
    await userEvent.click(within(dialog).getByRole('button', { name: 'Restaurar' }));
    await waitFor(() => {
      expect(restored).toHaveLength(1);
    });
    expect(restored[0]).toMatch(/\/scripts\/1\/actions\/restore$/);
  });
});

import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import QueuePage from '@/features/queue/QueuePage';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

describe('Fila: ações e painel de buckets', () => {
  const posts: string[] = [];

  beforeEach(() => {
    posts.length = 0;
    vi.stubGlobal(
      'EventSource',
      class {
        addEventListener() {}
        removeEventListener() {}
        close() {}
      },
    );
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : new Request(String(input), init);
        const path = new URL(request.url).pathname;
        if (request.method === 'POST') posts.push(path);
        if (path === '/api/v1/rate-buckets') {
          return Promise.resolve(
            json([
              {
                rate_key: 'gemini:flash',
                limits: { rpm: 15, rpd: 1500 },
                tokens_available: 12.5,
                day_used: 3,
                day_limit: 1500,
                penalty_until: null,
              },
            ]),
          );
        }
        if (path === '/api/v1/system/test-job')
          return Promise.resolve(json({ job_ids: ['a'] }, 202));
        return Promise.resolve(json({ items: [], next_cursor: null }));
      }),
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('gerar jobs de teste envia POST e o painel mostra o uso do dia', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/queue']}>
          <QueuePage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    expect(await screen.findByText('gemini:flash')).toBeInTheDocument();
    expect(screen.getByText(/Uso no dia: 3\/1500/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Gerar jobs de teste' }));

    await waitFor(() => {
      expect(posts).toContain('/api/v1/system/test-job');
    });
  });

  it('trocar o filtro de status envia o parâmetro à API', async () => {
    const urls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const request = input instanceof Request ? input : new Request(String(input));
        urls.push(request.url);
        return Promise.resolve(
          json(request.url.includes('rate-buckets') ? [] : { items: [], next_cursor: null }),
        );
      }),
    );
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/queue']}>
          <QueuePage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    fireEvent.change(await screen.findByLabelText('Status'), { target: { value: 'failed' } });

    await waitFor(() => {
      expect(
        urls.some((url) => url.includes('/api/v1/jobs') && url.includes('status=failed')),
      ).toBe(true);
    });
  });
});

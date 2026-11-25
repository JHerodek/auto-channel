import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import QueuePage from './QueuePage';

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function renderQueue(url: string, deployProfile: string) {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://x').pathname;
      if (path === '/api/v1/system/status') {
        return json({ credentials_need_reconnect: false, deploy_profile: deployProfile });
      }
      if (path === '/api/v1/agents') return json([]);
      if (path === '/api/v1/rate-buckets') return json([]);
      return json({ items: [], next_cursor: null });
    }),
  );
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <QueuePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

import { render } from '@testing-library/react';

describe('Fila: aba Agentes', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'EventSource',
      class {
        addEventListener() {}
        removeEventListener() {}
        close() {}
      },
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('aparece no perfil hybrid', async () => {
    renderQueue('/queue', 'hybrid');
    expect(await screen.findByRole('tab', { name: 'Agentes' })).toBeInTheDocument();
  });

  it('some fora do hybrid', async () => {
    renderQueue('/queue', 'desktop');
    await screen.findByText('Fila');
    expect(screen.queryByRole('tab', { name: 'Agentes' })).toBeNull();
  });
});

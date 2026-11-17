import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import QueuePage from '@/features/queue/QueuePage';

const jobs = [
  {
    id: 'j1',
    type: 'test.echo',
    status: 'queued',
    attempts: 0,
    max_attempts: 3,
    required_capability: 'io',
    backend: null,
    progress: null,
    progress_message: null,
    error: null,
  },
  {
    id: 'j2',
    type: 'render.segment',
    status: 'leased',
    attempts: 1,
    max_attempts: 3,
    required_capability: 'ffmpeg',
    backend: 'inline',
    progress: 0.5,
    progress_message: 'metade',
    error: null,
  },
];

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function renderQueue(url: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[url]}>
        <QueuePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('QueuePage', () => {
  beforeEach(() => {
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
      vi.fn((input: RequestInfo | URL) => {
        const url = new URL(urlOf(input), 'http://x');
        if (url.pathname === '/api/v1/rate-buckets') return json([]);
        const capability = url.searchParams.get('capability');
        const items = capability ? jobs.filter((j) => j.required_capability === capability) : jobs;
        return json({ items, next_cursor: null });
      }),
    );
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra as linhas e a barra de progresso', async () => {
    renderQueue('/queue');

    expect((await screen.findAllByText('render.segment'))[0]).toBeInTheDocument();
    const bar = screen.getAllByRole('progressbar')[1] as HTMLElement;
    expect(bar).toHaveAttribute('aria-valuenow', '50');
  });

  it('filtro de capacidade esconde os jobs de io', async () => {
    renderQueue('/queue?capability=ffmpeg');

    expect((await screen.findAllByText('render.segment'))[0]).toBeInTheDocument();
    expect(screen.queryByText('test.echo')).toBeNull();
    const table = screen.getAllByRole('table')[0] as HTMLElement;
    expect(within(table).getAllByRole('row')).toHaveLength(2); // cabeçalho + 1 linha
  });
});

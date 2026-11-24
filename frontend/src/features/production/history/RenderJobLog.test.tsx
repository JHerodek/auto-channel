import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { RenderJobLog } from './RenderJobLog';

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

function renderLog() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <RenderJobLog projectId="p1" productionId="pr1" renderId="r1" />
    </QueryClientProvider>,
  );
}

describe('RenderJobLog', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('não busca os logs até abrir o painel e então mostra os eventos', async () => {
    const fake = vi.fn((input: RequestInfo | URL) => {
      const url = new URL(urlOf(input), 'http://localhost');
      if (url.pathname.endsWith('/renders/r1/job-events')) {
        return Promise.resolve(
          json([
            {
              at: '2026-11-20T10:00:00Z',
              level: 'info',
              message: 'montagem iniciada',
              job_type: 'render.assemble',
            },
          ]),
        );
      }
      return Promise.resolve(json({ code: 'not_found' }));
    });
    vi.stubGlobal('fetch', fake);

    renderLog();
    expect(fake).not.toHaveBeenCalled();

    await userEvent.click(screen.getByText('Logs do render'));
    expect(await screen.findByText('montagem iniciada')).toBeInTheDocument();
    expect(screen.getByText('render.assemble')).toBeInTheDocument();
  });
});

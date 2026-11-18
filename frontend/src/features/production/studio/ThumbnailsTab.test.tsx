import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ThumbnailsTab } from './ThumbnailsTab';

const THUMBS = [
  { id: 't1', variant_index: 0, text: 'A', layout: 'text_left', asset_id: 'a1', is_selected: true },
  {
    id: 't2',
    variant_index: 1,
    text: 'B',
    layout: 'text_left',
    asset_id: 'a2',
    is_selected: false,
  },
];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function stubThumbs(): string[] {
  const calls: string[] = [];
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    calls.push(`${method} ${path}`);
    if (path.endsWith('/thumbnails') && method === 'GET') return Promise.resolve(json(THUMBS));
    if (path.endsWith('/actions/select')) return Promise.resolve(json({}));
    if (path.endsWith('/thumbnails/actions/regenerate')) {
      return Promise.resolve(json({ job_id: 'j1' }, 202));
    }
    return Promise.resolve(json({ code: 'not_found' }, 404));
  });
  return calls;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('ThumbnailsTab', () => {
  it('selects a variant through the endpoint and shows the chosen one as pressed', async () => {
    const calls = stubThumbs();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <ThumbnailsTab projectId="p1" productionId="prod1" />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();

    expect(await screen.findByRole('button', { name: 'Escolhida' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await user.click(screen.getByRole('button', { name: 'Escolher variante 2' }));

    expect(calls).toContain(
      'POST /api/v1/projects/p1/productions/prod1/thumbnails/t2/actions/select',
    );
  });

  it('queues a regeneration of the thumbnails', async () => {
    const calls = stubThumbs();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <ThumbnailsTab projectId="p1" productionId="prod1" />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Regenerar thumbnails' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Thumbnails enfileiradas');
    expect(calls).toContain(
      'POST /api/v1/projects/p1/productions/prod1/thumbnails/actions/regenerate',
    );
  });
});

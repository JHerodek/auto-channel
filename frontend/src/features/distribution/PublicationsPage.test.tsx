import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import PublicationsPage from '@/features/distribution/PublicationsPage';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal' };
const PUBLICATIONS = [
  {
    id: 'pub-1',
    production_title: 'Sono em 3 passos',
    platform: 'youtube',
    format: 'long',
    status: 'queued',
    scheduled_at: null,
    url: null,
    last_error: null,
    quota_units_used: 0,
  },
  {
    id: 'pub-2',
    production_title: 'Rotina noturna',
    platform: 'tiktok',
    format: 'short',
    status: 'failed',
    scheduled_at: null,
    url: null,
    last_error: 'o TikTok recusou a parte 2',
    quota_units_used: 0,
  },
  {
    id: 'pub-3',
    production_title: 'Respiração',
    platform: 'youtube',
    format: 'long',
    status: 'uploaded',
    scheduled_at: null,
    url: 'https://youtu.be/abc',
    last_error: null,
    quota_units_used: 1650,
  },
];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface Call {
  method: string;
  path: string;
  search: string;
}

/** fetch falso: lista as publicações (com filtro) e registra cada chamada da tela. */
function stubApi(publications = PUBLICATIONS) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), 'http://localhost');
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    calls.push({ method, path: url.pathname, search: url.search });
    if (url.pathname === '/api/v1/projects')
      return Promise.resolve(json({ items: [PROJECT], next_cursor: null }));
    if (url.pathname === '/api/v1/projects/p1/platforms') {
      return Promise.resolve(
        json([
          {
            id: 'acc-1',
            platform: 'tiktok',
            label: '@canal',
            status: 'connected',
            capabilities: {},
            quota: { used: 2, limit: 15, resets_at: null },
          },
        ]),
      );
    }
    if (url.pathname === '/api/v1/projects/p1/publications' && method === 'GET') {
      const platform = url.searchParams.get('platform');
      const items = platform
        ? publications.filter((item) => item.platform === platform)
        : publications;
      return Promise.resolve(json({ items, next_cursor: null }));
    }
    if (url.pathname.endsWith('/actions/retry')) {
      return Promise.resolve(json({ id: 'pub-2', status: 'queued' }, 202));
    }
    return Promise.resolve(json({ code: 'not_found' }, 404));
  });
  return calls;
}

function renderPage(path = '/p/canal/distribution') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/p/:slug/distribution" element={<PublicationsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('PublicationsPage', () => {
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

  it('shows the quota of each account with an accessible progress bar', async () => {
    stubApi();
    renderPage();
    const bar = await screen.findByRole('progressbar', { name: 'Cota usada' });
    expect(bar).toHaveAttribute('aria-valuenow', '2');
    expect(bar).toHaveAttribute('aria-valuemax', '15');
    expect(screen.getByText(/Seus posts ficam privados até a auditoria/)).toBeInTheDocument();
  });

  it('filters by platform through the URL', async () => {
    const calls = stubApi();
    renderPage('/p/canal/distribution?platform=tiktok');
    expect((await screen.findAllByText('Rotina noturna')).length).toBeGreaterThan(0);
    expect(screen.queryAllByText('Sono em 3 passos')).toHaveLength(0);
    expect(calls.some((call) => call.search.includes('platform=tiktok'))).toBe(true);
  });

  it('shows the failure as the UI text in the error column', async () => {
    stubApi();
    renderPage();
    const row = (await screen.findAllByText('Rotina noturna'))[0]?.closest('tr');
    if (!row) throw new Error('linha não encontrada');
    expect(within(row).getByText('o TikTok recusou a parte 2')).toBeInTheDocument();
  });

  it('disables cancel for published rows and enables retry only for failed', async () => {
    stubApi();
    renderPage();
    const published = (await screen.findAllByText('Respiração'))[0]?.closest('tr');
    const failed = screen.getAllByText('Rotina noturna')[0]?.closest('tr');
    if (!published || !failed) throw new Error('linhas não encontradas');
    expect(within(published).getByRole('button', { name: 'Cancelar' })).toBeDisabled();
    expect(within(failed).getByRole('button', { name: 'Tentar de novo' })).toBeEnabled();
    expect(within(failed).getByRole('button', { name: 'Cancelar' })).toBeDisabled();
  });

  it('retries a failed publication through the action endpoint', async () => {
    const calls = stubApi();
    renderPage();
    const failed = (await screen.findAllByText('Rotina noturna'))[0]?.closest('tr');
    if (!failed) throw new Error('linha não encontrada');
    await userEvent.click(within(failed).getByRole('button', { name: 'Tentar de novo' }));
    await waitFor(() => {
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: 'POST',
          path: '/api/v1/projects/p1/publications/pub-2/actions/retry',
        }),
      );
    });
  });
});

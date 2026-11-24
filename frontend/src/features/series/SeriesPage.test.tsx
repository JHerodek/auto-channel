import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import SeriesPage from './SeriesPage';

const SERIES = '/api/v1/projects/p1/series';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/p/canal/series']}>
        <Routes>
          <Route path="/p/:slug/series" element={<SeriesPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('SeriesPage', () => {
  it('lists the project series and creates a new one', async () => {
    const created: unknown[] = [];
    let items: Array<{ id: string; name: string; description: string }> = [
      { id: 's1', name: 'Rotina noturna', description: '' },
    ];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        // o cliente OpenAPI envia um Request; as rotas simples chegam como (url, init)
        const request = input instanceof Request ? input : null;
        const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
        const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
        if (path === '/api/v1/projects') {
          return json({ items: [{ id: 'p1', slug: 'canal' }], next_cursor: null });
        }
        if (path === SERIES && method === 'POST') {
          const text = request
            ? await request.text()
            : ((init?.body as string | undefined) ?? '{}');
          const body = JSON.parse(text) as { name: string };
          created.push(body);
          items = [...items, { id: 's2', name: body.name, description: '' }];
          return json({ id: 's2' }, 201);
        }
        if (path === SERIES) return json(items);
        return json({ code: 'test.unexpected', title: path }, 404);
      }),
    );
    renderPage();
    const user = userEvent.setup();

    expect(await screen.findByRole('heading', { name: 'Rotina noturna' })).toBeInTheDocument();
    await user.type(screen.getByRole('textbox', { name: 'Nome da série' }), 'Dicas de sono');
    await user.click(screen.getByRole('button', { name: 'Criar série' }));

    await waitFor(() => {
      expect(created).toEqual([expect.objectContaining({ name: 'Dicas de sono' })]);
    });
  });

  it('shows the empty state when the project has no series', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const path = new URL(urlOf(input), 'http://localhost').pathname;
        if (path === '/api/v1/projects') {
          return json({ items: [{ id: 'p1', slug: 'canal' }], next_cursor: null });
        }
        if (path === SERIES) return json([]);
        return json({ code: 'test.unexpected', title: path }, 404);
      }),
    );
    renderPage();

    expect(await screen.findByText('Nenhuma série ainda')).toBeInTheDocument();
  });

  it('toggles auto_playlist and links the YouTube playlist once it exists', async () => {
    const patches: unknown[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const request = input instanceof Request ? input : null;
        const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
        const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
        if (path === '/api/v1/projects') {
          return json({ items: [{ id: 'p1', slug: 'canal' }], next_cursor: null });
        }
        if (path === `${SERIES}/s1` && method === 'PATCH') {
          const text = request
            ? await request.text()
            : ((init?.body as string | undefined) ?? '{}');
          patches.push(JSON.parse(text));
          return json({ id: 's1' });
        }
        if (path === SERIES) {
          return json([
            {
              id: 's1',
              project_id: 'p1',
              name: 'Rotina noturna',
              description: '',
              position: 0,
              auto_playlist: true,
              youtube_playlist_id: 'PL123',
              created_at: '2026-11-01T00:00:00Z',
              updated_at: '2026-11-01T00:00:00Z',
            },
          ]);
        }
        return json({ code: 'test.unexpected', title: path }, 404);
      }),
    );
    renderPage();
    const user = userEvent.setup();

    const link = await screen.findByRole('link', { name: 'Abrir playlist no YouTube' });
    expect(link).toHaveAttribute('href', 'https://www.youtube.com/playlist?list=PL123');
    expect(link).toHaveAttribute('rel', 'noopener noreferrer');

    await user.click(screen.getByRole('checkbox', { name: /Adicionar os vídeos/ }));
    await waitFor(() => {
      expect(patches).toEqual([{ auto_playlist: false }]);
    });
  });
});

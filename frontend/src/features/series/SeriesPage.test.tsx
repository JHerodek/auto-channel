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
});

import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
import KeywordsTab from '@/features/strategy/KeywordsTab';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal' };
const REPORT = {
  report_id: 'r1',
  seed: 'sono',
  created_at: '2026-11-24T12:00:00Z',
  youtube_suggest: false,
  warnings: [],
  items: [
    {
      term: 'como dormir melhor',
      score: 0.82,
      sources: ['llm', 'youtube'],
      popularity: 0.7,
      in_titles: false,
    },
    { term: 'chá para relaxar', score: 0.3, sources: ['llm'], popularity: 0.3, in_titles: true },
  ],
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface Call {
  method: string;
  path: string;
  body: unknown;
}

/** fetch falso: devolve o relatório dado e registra cada chamada feita pela tela. */
function stubApi(report: unknown = REPORT) {
  const calls: Call[] = [];
  const respond = (
    input: RequestInfo | URL,
    init: RequestInit | undefined,
    raw: string,
  ): Response => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const body: unknown = raw === '' ? undefined : (JSON.parse(raw) as unknown);
    calls.push({ method, path, body });
    if (path === '/api/v1/projects') return json({ items: [PROJECT], next_cursor: null });
    if (path === '/api/v1/jobs') return json({ items: [], next_cursor: null });
    if (path === '/api/v1/projects/p1/strategy/keywords' && method === 'GET') {
      return json(report);
    }
    if (path === '/api/v1/projects/p1/strategy/keywords/actions/create-idea') {
      return json(
        {
          id: 'i1',
          project_id: 'p1',
          series_id: null,
          title: 'como dormir melhor',
          angle: '',
          rationale: '',
          keywords: ['como dormir melhor'],
          source: 'trend',
          score: null,
          status: 'new',
          created_at: '2026-11-24T12:00:00Z',
          updated_at: '2026-11-24T12:00:00Z',
        },
        201,
      );
    }
    if (path === '/api/v1/projects/p1/strategy/keywords/actions/search') {
      return json({ job_id: 'j1' }, 202);
    }
    return json({ code: 'not_found' }, 404);
  };
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    // O cliente tipado envia `Request`: o corpo é lido de lá quando vem assim.
    const raw =
      input instanceof Request
        ? await input.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
    return respond(input, init, raw);
  });
  return calls;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={['/p/canal/strategy']}>
          <Routes>
            <Route path="/p/:slug/strategy" element={<KeywordsTab />} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('KeywordsTab', () => {
  beforeEach(() => {
    vi.stubGlobal('EventSource', undefined);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows the ranked terms and creates an idea with the keyword as trend', async () => {
    const calls = stubApi();
    const user = userEvent.setup();
    renderTab();

    const table = await screen.findByRole('table');
    expect(await within(table).findByText('como dormir melhor')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Criar ideia: como dormir melhor' }));

    await waitFor(() => {
      expect(
        calls.some(
          (call) =>
            call.method === 'POST' &&
            call.path === '/api/v1/projects/p1/strategy/keywords/actions/create-idea' &&
            JSON.stringify(call.body) === JSON.stringify({ term: 'como dormir melhor' }),
        ),
      ).toBe(true);
    });
    expect(await screen.findByRole('status')).toHaveTextContent(
      'Ideia criada a partir de "como dormir melhor"',
    );
  });

  it('rejects a seed that is too short without calling the search endpoint', async () => {
    const calls = stubApi();
    const user = userEvent.setup();
    renderTab();
    await screen.findByRole('table');

    await user.type(screen.getByLabelText('Tema'), 'x');
    await user.click(screen.getByRole('button', { name: 'Pesquisar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('de 2 a 120');
    expect(calls.some((call) => call.path.endsWith('/actions/search'))).toBe(false);
  });

  it('offers one search action in the empty state that runs the same search', async () => {
    const calls = stubApi({ ...REPORT, items: [] });
    const user = userEvent.setup();
    renderTab();

    const button = await screen.findByRole('button', { name: 'Buscar palavras-chave' });
    await user.click(button);
    expect(await screen.findByRole('alert')).toHaveTextContent('2 a 120 caracteres');
    expect(calls.some((call) => call.path.endsWith('/actions/search'))).toBe(false);

    await user.type(screen.getByLabelText('Tema'), 'sono do bebê');
    await user.click(button);
    await waitFor(() => {
      expect(
        calls.some((call) => call.method === 'POST' && call.path.endsWith('/actions/search')),
      ).toBe(true);
    });
  });
});

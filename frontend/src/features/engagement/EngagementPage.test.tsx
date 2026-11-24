import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import EngagementPage from './EngagementPage';

const HOSTILE = '<img src=x onerror="alert(1)">Oi';

const COMMENTS = [
  {
    id: 'c1',
    publication_id: 'pub1',
    author_name: 'Ana',
    text: HOSTILE,
    published_at: '2026-11-01T10:00:00Z',
    like_count: 0,
    risk_flags: [],
    status: 'drafted',
    reply: { id: 'r1', status: 'draft', draft_text: 'Obrigado!', final_text: null, model: 'fake' },
  },
  {
    id: 'c2',
    publication_id: 'pub1',
    author_name: 'Bruno',
    text: 'quero acabar com tudo',
    published_at: '2026-11-01T11:00:00Z',
    like_count: 0,
    risk_flags: ['crisis'],
    status: 'flagged',
    reply: null,
  },
];

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

const posts: unknown[] = [];

function installFetch() {
  const fake = vi.fn(async (input: RequestInfo | URL) => {
    // O cliente tipado (openapi-fetch) chama fetch com um Request: lê método, URL e corpo dele.
    const request = input instanceof Request ? input : new Request(urlOf(input));
    const parsed = new URL(request.url);
    const method = request.method.toUpperCase();
    if (parsed.pathname === '/api/v1/projects') {
      return json({
        items: [{ id: 'p1', name: 'Canal', slug: 'canal', timezone: 'UTC' }],
        next_cursor: null,
      });
    }
    if (parsed.pathname === '/api/v1/projects/p1/comments' && method === 'GET') {
      const status = parsed.searchParams.get('status');
      const rows = status ? COMMENTS.filter((item) => item.status === status) : COMMENTS;
      return json(rows);
    }
    if (method === 'POST' && parsed.pathname.endsWith('/actions/approve-reply')) {
      posts.push(JSON.parse(await request.text()));
      return json({ id: 'c2' }, 202);
    }
    return json({ code: 'not_found' }, 404);
  });
  vi.stubGlobal('fetch', fake);
  return fake;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/p/canal/engagement']}>
        <Routes>
          <Route path="/p/:slug/engagement" element={<EngagementPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('EngagementPage', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    posts.length = 0;
  });

  it('mostra o texto do comentário literal, sem renderizar HTML', async () => {
    installFetch();
    const { container } = renderPage();

    expect(await screen.findByText(HOSTILE)).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
  });

  it('não envia resposta sinalizada sem a confirmação e sem texto humano', async () => {
    installFetch();
    renderPage();
    await userEvent.click(await screen.findByRole('button', { name: 'Sinalizados' }));

    const approve = await screen.findByRole('button', { name: 'Aprovar e enviar' });
    expect(approve).toBeDisabled();

    await userEvent.type(screen.getByRole('textbox', { name: 'Resposta' }), 'Obrigado por avisar');
    expect(approve).toBeDisabled();

    await userEvent.click(screen.getByRole('checkbox'));
    expect(approve).toBeEnabled();
    await userEvent.click(approve);

    await waitFor(() => {
      expect(posts).toEqual([{ text: 'Obrigado por avisar', confirm_flagged: true }]);
    });
  });

  it('aprova o rascunho com a tecla A quando o cartão está em foco', async () => {
    installFetch();
    renderPage();
    const card = (await screen.findByRole('heading', { name: 'Ana' })).closest('article');
    if (!card) throw new Error('cartão não encontrado');

    card.focus();
    await userEvent.keyboard('a');

    await waitFor(() => {
      expect(posts).toEqual([{ text: 'Obrigado!', confirm_flagged: false }]);
    });
  });

  it('filtra a lista pelo status escolhido', async () => {
    const fake = installFetch();
    renderPage();
    await screen.findByText('Ana');

    await userEvent.click(screen.getByRole('button', { name: 'Sinalizados' }));

    await waitFor(() => {
      const urls = fake.mock.calls.map(([input]) =>
        input instanceof Request ? input.url : urlOf(input),
      );
      expect(urls.some((url) => url.includes('status=flagged'))).toBe(true);
    });
    expect(await screen.findByText('Bruno')).toBeInTheDocument();
    expect(screen.queryByText('Ana')).not.toBeInTheDocument();
  });
});

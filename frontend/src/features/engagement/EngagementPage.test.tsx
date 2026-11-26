import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import EngagementPage from './EngagementPage';

const COMMENTS = '/api/v1/projects/p1/comments';
const REGENERATE = '/api/v1/projects/p1/comments/c1/actions/regenerate-draft';
const APPROVE = '/api/v1/projects/p1/comments/c1/actions/approve-reply';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

function comment(overrides: Record<string, unknown>) {
  return {
    id: 'c1',
    publication_id: 'pub1',
    author_name: 'Maria',
    text: 'Posso trocar banana por maçã?',
    published_at: '2026-11-20T12:00:00Z',
    like_count: 0,
    risk_flags: [],
    status: 'drafted',
    reply: { id: 'r1', status: 'draft', draft_text: 'Pode sim!', final_text: null },
    ...overrides,
  };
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

let regenerations: string[] = [];
let listQueries: string[] = [];

/** Stub do fetch: devolve `items` na listagem e registra as chamadas de aprovação. */
function stubApi(items: unknown[]) {
  const approvals: unknown[] = [];
  regenerations = [];
  listQueries = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const request = input instanceof Request ? input : null;
      const method = (request?.method ?? init?.method ?? 'GET').toUpperCase();
      const path = new URL(request?.url ?? urlOf(input), 'http://localhost').pathname;
      if (path === '/api/v1/projects') {
        return json({ items: [{ id: 'p1', slug: 'canal' }], next_cursor: null });
      }
      if (path === COMMENTS && method === 'GET') {
        listQueries.push(new URL(request?.url ?? urlOf(input), 'http://localhost').search);
        return json(items);
      }
      if (path === REGENERATE && method === 'POST') {
        regenerations.push(path);
        return json({ job_id: 'j1' }, 202);
      }
      if (path === APPROVE && method === 'POST') {
        const text = request ? await request.text() : ((init?.body as string | undefined) ?? '{}');
        approvals.push(JSON.parse(text));
        return json({ id: 'c1' }, 202);
      }
      return json({ detail: 'não previsto no teste' }, 500);
    }),
  );
  return approvals;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('EngagementPage', () => {
  it('renders comment text as plain text, never as markup', async () => {
    stubApi([comment({ text: '<img src=x onerror="alert(1)">', reply: null, status: 'new' })]);
    const { container } = renderPage();

    expect(await screen.findByText('<img src=x onerror="alert(1)">')).toBeInTheDocument();
    expect(container.querySelector('img')).toBeNull();
  });

  it('approves the draft shown on screen, exactly once', async () => {
    const approvals = stubApi([comment({})]);
    renderPage();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Aprovar e enviar' }));

    await waitFor(() => {
      expect(approvals).toEqual([{ text: 'Pode sim!', confirm_flagged: false }]);
    });
  });

  it('keeps a flagged comment locked until a human writes the reply and confirms it', async () => {
    const approvals = stubApi([
      comment({
        risk_flags: ['crisis'],
        status: 'flagged',
        reply: null,
        text: 'Não aguento mais viver assim',
      }),
    ]);
    renderPage();
    const user = userEvent.setup();

    const approve = await screen.findByRole('button', { name: 'Aprovar e enviar' });
    expect(approve).toBeDisabled();

    await user.type(screen.getByRole('textbox'), 'Sinto muito. Procure ajuda agora.');
    expect(approve).toBeDisabled();

    await user.click(screen.getByRole('checkbox'));
    expect(approve).toBeEnabled();

    await user.click(approve);
    await waitFor(() => {
      expect(approvals).toEqual([
        { text: 'Sinto muito. Procure ajuda agora.', confirm_flagged: true },
      ]);
    });
  });

  it('does not offer approval for a comment without a draft', async () => {
    stubApi([comment({ status: 'replied', reply: null })]);
    renderPage();

    await screen.findByText('Posso trocar banana por maçã?');
    expect(screen.queryByRole('button', { name: 'Aprovar e enviar' })).toBeNull();
  });

  it('the A key asks for confirmation before sending a public reply', async () => {
    const approvals = stubApi([comment({})]);
    renderPage();
    const card = await screen.findByRole('article');

    card.focus();
    fireEvent.keyDown(card, { key: 'a' });

    const dialog = await screen.findByRole('dialog');
    expect(dialog).toHaveTextContent('Pode sim!');
    expect(approvals).toEqual([]);

    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancelar' }));
    expect(approvals).toEqual([]);

    fireEvent.keyDown(card, { key: 'a' });
    fireEvent.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Aprovar e enviar' }),
    );
    await waitFor(() => {
      expect(approvals).toEqual([{ text: 'Pode sim!', confirm_flagged: false }]);
    });
  });

  it('filters with toggle buttons (aria-pressed), not tabs', async () => {
    stubApi([comment({})]);
    renderPage();
    await screen.findByRole('article');

    expect(screen.queryByRole('tab')).toBeNull();
    const drafted = screen.getByRole('button', { name: 'Rascunhados' });
    expect(drafted).toHaveAttribute('aria-pressed', 'true');
  });

  it('replaces the editable draft when the AI generates another one', async () => {
    let items = [comment({})];
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const path = new URL(
          input instanceof Request ? input.url : urlOf(input),
          'http://localhost',
        ).pathname;
        if (path === '/api/v1/projects') {
          return json({ items: [{ id: 'p1', slug: 'canal' }], next_cursor: null });
        }
        return json(items);
      }),
    );
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/p/canal/engagement']}>
          <Routes>
            <Route path="/p/:slug/engagement" element={<EngagementPage />} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    expect(await screen.findByRole('textbox')).toHaveValue('Pode sim!');

    items = [
      comment({
        reply: { id: 'r2', status: 'draft', draft_text: 'Claro, maçã funciona!', final_text: null },
      }),
    ];
    await client.invalidateQueries({ queryKey: ['get', '/api/v1/projects/{project_id}/comments'] });

    await waitFor(() => {
      expect(screen.getByRole('textbox')).toHaveValue('Claro, maçã funciona!');
    });
  });

  it('retry refetches the projects and the comments', async () => {
    let projectCalls = 0;
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const path = new URL(
          input instanceof Request ? input.url : urlOf(input),
          'http://localhost',
        ).pathname;
        if (path === '/api/v1/projects') {
          projectCalls += 1;
          return json({ code: 'boom', title: 'Falhou', status: 500 }, 500);
        }
        return json([]);
      }),
    );
    renderPage();
    const retry = await screen.findByRole('button', { name: /tentar de novo/i });
    await userEvent.click(retry);

    await waitFor(() => {
      expect(projectCalls).toBe(2);
    });
  });

  it('asks for a new suggestion without sending anything', async () => {
    const approvals = stubApi([comment({})]);
    renderPage();

    await userEvent.click(await screen.findByRole('button', { name: /Nova sugestão/ }));

    await waitFor(() => {
      expect(regenerations).toHaveLength(1);
    });
    expect(approvals).toEqual([]);
  });

  it('offers no new suggestion for flagged comments', async () => {
    stubApi([comment({ risk_flags: ['crisis'], status: 'flagged', reply: null })]);
    renderPage();

    await screen.findByRole('button', { name: 'Aprovar e enviar' });
    expect(screen.queryByRole('button', { name: /Nova sugestão/ })).toBeNull();
  });

  it('filters by platform through the query string', async () => {
    stubApi([comment({})]);
    renderPage();
    await screen.findByRole('article');
    expect(listQueries.at(-1)).not.toContain('platform');

    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Plataforma' }), 'tiktok');

    await waitFor(() => {
      expect(listQueries.at(-1)).toContain('platform=tiktok');
    });
  });
});

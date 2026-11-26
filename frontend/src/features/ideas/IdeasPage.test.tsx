import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import IdeasPage from '@/features/ideas/IdeasPage';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal' };
const IDEA = {
  id: 'i1',
  project_id: 'p1',
  series_id: null,
  title: '5 hábitos para dormir melhor',
  angle: 'Rotina simples',
  rationale: 'motivo',
  keywords: ['sono', 'rotina'],
  source: 'ai',
  score: '0.8000',
  status: 'new',
  created_at: '2026-11-18T12:00:00Z',
  updated_at: '2026-11-18T12:00:00Z',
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
}

/** fetch falso: devolve as ideias dadas e registra cada chamada feita pela tela. */
function stubApi(ideas: unknown[], approveStatus = 200) {
  const calls: Call[] = [];
  const respond = (input: RequestInfo | URL, init?: RequestInit): Response => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    calls.push({ method, path });
    if (path === '/api/v1/projects') return json({ items: [PROJECT], next_cursor: null });
    if (path === '/api/v1/jobs') return json({ items: [], next_cursor: null });
    if (path === '/api/v1/projects/p1/ideas' && method === 'GET') {
      return json({ items: ideas, next_cursor: null });
    }
    if (path === '/api/v1/projects/p1/ideas/i1/actions/approve') {
      return approveStatus === 200
        ? json({ ...IDEA, status: 'approved' })
        : json({ title: 'Ideia não pode ser aprovada', status: approveStatus }, approveStatus);
    }
    return json({ code: 'not_found' }, 404);
  };
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) =>
    Promise.resolve(respond(input, init)),
  );
  return calls;
}

function renderIdeas() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/p/canal/ideas']}>
        <Routes>
          <Route path="/p/:slug/ideas" element={<IdeasPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('IdeasPage', () => {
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

  it('shows the empty state with a single generate action', async () => {
    stubApi([]);
    renderIdeas();
    expect(await screen.findByText('Nenhuma ideia ainda')).toBeInTheDocument();
    const buttons = screen.getAllByRole('button', { name: 'Gerar ideias' });
    expect(buttons.length).toBeGreaterThan(0);
  });

  it('approves an idea through the action endpoint', async () => {
    const calls = stubApi([IDEA]);
    renderIdeas();
    const row = (await screen.findByText(IDEA.title)).closest('tr');
    if (!row) throw new Error('linha da ideia não encontrada');
    await userEvent.click(within(row).getByRole('button', { name: 'Aprovar' }));
    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/projects/p1/ideas/i1/actions/approve',
      });
    });
  });

  it('rejects a manual title shorter than the minimum without calling the API', async () => {
    const calls = stubApi([]);
    renderIdeas();
    await screen.findByText('Nenhuma ideia ainda');
    await userEvent.type(screen.getByLabelText('Nova ideia manual'), 'oi');
    await userEvent.click(screen.getByRole('button', { name: 'Adicionar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'O título precisa ter pelo menos 5 caracteres.',
    );
    expect(calls.some((call) => call.method === 'POST')).toBe(false);
  });

  it('shows the problem title when an action fails', async () => {
    stubApi([IDEA], 409);
    renderIdeas();
    const row = (await screen.findByText(IDEA.title)).closest('tr');
    if (!row) throw new Error('linha da ideia não encontrada');
    await userEvent.click(within(row).getByRole('button', { name: 'Aprovar' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Ideia não pode ser aprovada');
  });
});

describe('IdeasPage, atalhos e rejeição', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('a tecla A aprova uma ideia nova pela linha da tabela', async () => {
    const calls = stubApi([IDEA]);
    renderIdeas();
    const row = (await screen.findByText(IDEA.title)).closest('tr');
    if (!row) throw new Error('linha da ideia não encontrada');
    fireEvent.keyDown(row, { key: 'a' });
    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/projects/p1/ideas/i1/actions/approve',
      });
    });
  });

  it('a tecla A não faz nada em uma ideia que já foi decidida', async () => {
    const calls = stubApi([{ ...IDEA, status: 'approved' }]);
    renderIdeas();
    const row = (await screen.findByText(IDEA.title)).closest('tr');
    if (!row) throw new Error('linha da ideia não encontrada');
    fireEvent.keyDown(row, { key: 'a' });
    await new Promise((resolve) => {
      setTimeout(resolve, 20);
    });
    expect(calls.some((call) => call.method === 'POST')).toBe(false);
  });

  it('rejeitar uma ideia chama a ação de rejeição', async () => {
    const calls = stubApi([IDEA]);
    renderIdeas();
    const row = (await screen.findByText(IDEA.title)).closest('tr');
    if (!row) throw new Error('linha da ideia não encontrada');
    await userEvent.click(within(row).getByRole('button', { name: 'Rejeitar' }));
    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/projects/p1/ideas/i1/actions/reject',
      });
    });
  });
});

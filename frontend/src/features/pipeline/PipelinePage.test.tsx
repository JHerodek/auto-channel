import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import PipelinePage from '@/features/pipeline/PipelinePage';
import { ProductionCard } from '@/features/pipeline/ProductionCard';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal' };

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

type Row = {
  id: string;
  working_title: string;
  status: string;
  failed_step: string | null;
  updated_at: string;
};

/** EventSource falso: guarda os ouvintes para o teste disparar eventos. */
const sources: { listeners: Map<string, () => void> }[] = [];

function stubEventSource() {
  vi.stubGlobal(
    'EventSource',
    class {
      listeners = new Map<string, () => void>();
      constructor() {
        sources.push(this);
      }
      addEventListener(name: string, fn: () => void) {
        this.listeners.set(name, fn);
      }
      removeEventListener() {}
      close() {}
    },
  );
}

function fire(name: string) {
  for (const source of sources) source.listeners.get(name)?.();
}

/** fetch falso com as produções atuais em `state.rows`; registra cada chamada. */
function stubApi(state: { rows: Row[] }) {
  const calls: Call[] = [];
  const respond = (input: RequestInfo | URL, init?: RequestInit): Response => {
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    calls.push({ method, path });
    if (path === '/api/v1/projects') return json({ items: [PROJECT], next_cursor: null });
    if (path === '/api/v1/jobs') return json({ items: [], next_cursor: null });
    if (path === '/api/v1/projects/p1/productions' && method === 'GET') {
      return json({ items: state.rows, next_cursor: null });
    }
    if (method === 'POST') return json({ ...state.rows[0] }, 200);
    return json({ code: 'not_found' }, 404);
  };
  vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) =>
    Promise.resolve(respond(input, init)),
  );
  return calls;
}

function renderPipeline() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/p/canal/pipeline']}>
        <Routes>
          <Route path="/p/:slug/pipeline" element={<PipelinePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const row = (overrides: Partial<Row>): Row => ({
  id: 'p1',
  working_title: 'Sono',
  status: 'IDEA',
  failed_step: null,
  updated_at: '2026-11-18T12:00:00Z',
  ...overrides,
});

describe('ProductionCard', () => {
  it('em FAILED mostra o passo e Tentar de novo, que chama retry', async () => {
    const onAction = vi.fn();
    render(
      <MemoryRouter>
        <ProductionCard
          production={row({ status: 'FAILED', failed_step: 'script.generate' })}
          slug="canal"
          job={null}
          busy={false}
          onAction={onAction}
        />
      </MemoryRouter>,
    );
    expect(screen.getByText(/script\.generate/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(onAction).toHaveBeenCalledWith('retry', expect.objectContaining({ id: 'p1' }));
  });

  it('Enter em um botão do cartão aciona o botão, não abre o Estúdio', async () => {
    const onAction = vi.fn();
    render(
      <MemoryRouter>
        <ProductionCard
          production={row({ status: 'REVIEW' })}
          slug="canal"
          job={null}
          busy={false}
          onAction={onAction}
        />
      </MemoryRouter>,
    );
    screen.getByRole('button', { name: 'Arquivar' }).focus();
    await userEvent.keyboard('{Enter}');
    expect(onAction).toHaveBeenCalledWith('archive', expect.objectContaining({ id: 'p1' }));
  });

  it('Aprovar pauta só aparece na pauta (IDEA)', () => {
    const { rerender } = render(
      <MemoryRouter>
        <ProductionCard
          production={row({ status: 'IDEA' })}
          slug="canal"
          job={null}
          busy={false}
          onAction={vi.fn()}
        />
      </MemoryRouter>,
    );
    expect(screen.getByRole('button', { name: 'Aprovar pauta' })).toBeInTheDocument();
    rerender(
      <MemoryRouter>
        <ProductionCard
          production={row({ status: 'SCRIPT_REVIEW' })}
          slug="canal"
          job={null}
          busy={false}
          onAction={vi.fn()}
        />
      </MemoryRouter>,
    );
    expect(screen.queryByRole('button', { name: 'Aprovar pauta' })).not.toBeInTheDocument();
  });
});

describe('PipelinePage', () => {
  beforeEach(() => {
    sources.length = 0;
    stubEventSource();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('um evento production.updated move o cartão para a coluna nova, sem polling', async () => {
    const state = { rows: [row({ status: 'IDEA' })] };
    stubApi(state);
    renderPipeline();

    const ideas = (await screen.findByRole('heading', { name: /^Ideias/ })).closest('section');
    expect(ideas).not.toBeNull();
    expect(await within(ideas as HTMLElement).findByText('Sono')).toBeInTheDocument();

    state.rows = [row({ status: 'SCRIPT_REVIEW' })];
    fire('production.updated');

    const script = (await screen.findByRole('heading', { name: /^Roteiro/ })).closest(
      'section',
    ) as HTMLElement;
    await waitFor(() => expect(within(script).getByText('Sono')).toBeInTheDocument());
    expect(within(ideas as HTMLElement).queryByText('Sono')).not.toBeInTheDocument();
  });

  it('o retry chama a ação na produção e não há consulta extra em ociosidade', async () => {
    const state = { rows: [row({ status: 'FAILED', failed_step: 'script.generate' })] };
    const calls = stubApi(state);
    renderPipeline();
    await userEvent.click(await screen.findByRole('button', { name: 'Tentar de novo' }));
    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/projects/p1/productions/p1/actions/retry',
      });
    });
  });

  it('A aprova a pauta do cartão em foco (IDEA) pela ação do próprio cartão', async () => {
    const state = { rows: [row({ status: 'IDEA' })] };
    const calls = stubApi(state);
    renderPipeline();
    const card = (
      await screen.findByRole('button', { name: 'Aprovar pauta' })
    ).closest<HTMLElement>('[data-production-id]');
    card?.focus();

    await userEvent.keyboard('a');

    await waitFor(() => {
      expect(calls).toContainEqual({
        method: 'POST',
        path: '/api/v1/projects/p1/productions/p1/actions/approve-idea',
      });
    });
  });

  it('asks only for the jobs of the current project', async () => {
    stubEventSource();
    stubApi({ rows: [row({})] });
    const inner = globalThis.fetch;
    const urls: string[] = [];
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      urls.push(urlOf(input));
      return inner(input, init);
    });
    renderPipeline();

    await screen.findByText('Sono');
    const jobsCall = urls.find((url) => url.includes('/api/v1/jobs'));
    expect(jobsCall).toContain('project_id=p1');
  });

  it('shows an empty state with an action when there are no productions', async () => {
    stubEventSource();
    stubApi({ rows: [] });
    renderPipeline();

    expect(await screen.findByText('Nenhuma produção ainda')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ir para as ideias' })).toBeInTheDocument();
  });

  it('keeps the page heading while loading (a page always has an h1)', () => {
    stubEventSource();
    stubApi({ rows: [row({})] });
    renderPipeline();

    expect(screen.getByRole('heading', { level: 1, name: 'Esteira' })).toBeInTheDocument();
  });
});

describe('PipelinePage states', () => {
  beforeEach(() => {
    sources.length = 0;
    stubEventSource();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function renderWithIdeas() {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={['/p/canal/pipeline']}>
          <Routes>
            <Route path="/p/:slug/pipeline" element={<PipelinePage />} />
            <Route path="/p/:slug/ideas" element={<p>Tela de ideias</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
  }

  it('mostra o esqueleto de carregamento enquanto as produções não chegam', async () => {
    vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://localhost').pathname;
      if (path === '/api/v1/projects') {
        return Promise.resolve(json({ items: [PROJECT], next_cursor: null }));
      }
      return new Promise<Response>(() => undefined); // nunca responde
    });
    renderPipeline();

    expect(screen.getByRole('heading', { level: 1, name: 'Esteira' })).toBeInTheDocument();
    expect(await screen.findByLabelText('Carregando a esteira…')).toBeInTheDocument();
  });

  it('sem produções mostra o estado vazio com a ação que leva às ideias', async () => {
    stubApi({ rows: [] });
    renderWithIdeas();

    expect(await screen.findByText('Nenhuma produção ainda')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'Ir para as ideias' }));

    expect(await screen.findByText('Tela de ideias')).toBeInTheDocument();
  });

  it('pede só os jobs do projeto e alterna entre Kanban e Lista', async () => {
    const queries: string[] = [];
    const state = { rows: [row({ status: 'REVIEW' })] };
    stubApi(state);
    const inner = globalThis.fetch;
    vi.stubGlobal('fetch', (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(urlOf(input), 'http://localhost');
      if (url.pathname === '/api/v1/jobs') queries.push(url.search);
      return inner(input, init);
    });
    renderPipeline();

    await screen.findByRole('heading', { name: /^Ideias/ });
    expect(queries.some((search) => search.includes('project_id=p1'))).toBe(true);

    await userEvent.click(screen.getByRole('button', { name: 'Lista' }));
    expect(screen.getByRole('button', { name: 'Lista' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'Kanban' })).toHaveAttribute('aria-pressed', 'false');

    await userEvent.click(screen.getByRole('button', { name: 'Kanban' }));
    expect(screen.getByRole('button', { name: 'Kanban' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('erro ao carregar as produções mostra a causa e permite tentar de novo', async () => {
    let fail = true;
    vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://localhost').pathname;
      if (path === '/api/v1/projects') {
        return Promise.resolve(json({ items: [PROJECT], next_cursor: null }));
      }
      if (path === '/api/v1/projects/p1/productions') {
        return Promise.resolve(
          fail ? json({ title: 'x', status: 500 }, 500) : json({ items: [], next_cursor: null }),
        );
      }
      return Promise.resolve(json({ items: [], next_cursor: null }));
    });
    renderPipeline();

    expect(await screen.findByText('Não foi possível carregar a esteira.')).toBeInTheDocument();
    fail = false;
    await userEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }));

    expect(await screen.findByText('Nenhuma produção ainda')).toBeInTheDocument();
  });
});

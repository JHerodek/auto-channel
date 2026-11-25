import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import type { ReactElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
import HooksTab from '@/features/strategy/HooksTab';
import KeywordsTab from '@/features/strategy/KeywordsTab';
import MonetizationTab, { verifiedDate } from '@/features/strategy/MonetizationTab';
import { urlOf } from '@/lib/text';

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
  body: unknown;
}

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal', timezone: 'UTC' };

type Handler = (call: Call) => Response | undefined;

function stub(handler: Handler, projects: unknown[] = [PROJECT]): Call[] {
  const calls: Call[] = [];
  vi.stubGlobal('EventSource', undefined);
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(urlOf(input), 'http://localhost');
    const raw =
      input instanceof Request
        ? await input.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const call: Call = {
      method,
      path: url.pathname,
      search: url.search,
      body: raw === '' ? undefined : (JSON.parse(raw) as unknown),
    };
    calls.push(call);
    if (call.path === '/api/v1/projects') return json({ items: projects, next_cursor: null });
    return handler(call) ?? json({ code: 'not_found' }, 404);
  });
  return calls;
}

function mount(element: ReactElement, route: string, path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const spy = vi.spyOn(client, 'invalidateQueries');
  render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={[route]}>
          <Routes>
            <Route path={path} element={element} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
  return { client, spy };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

const HOOKS = {
  min_samples: 3,
  sample_size: 5,
  types: [
    {
      hook_type: 'question',
      sample_size: 3,
      enough_data: true,
      mean_avg_view_pct: 0.5,
      mean_retention_15s: 0.6,
    },
  ],
  examples: [],
};

describe('abas da Estratégia: slug inexistente', () => {
  it.each([
    ['Ganchos', <HooksTab key="h" />],
    ['Monetização', <MonetizationTab key="m" />],
    ['Palavras-chave', <KeywordsTab key="k" />],
  ])('%s mostra "Projeto não encontrado"', async (_name, element) => {
    stub(() => undefined, []);
    mount(element, '/p/x/strategy', '/p/:slug/strategy');
    expect(await screen.findByText('Projeto não encontrado.')).toBeInTheDocument();
  });
});

describe('HooksTab', () => {
  it('ao aplicar a diretriz invalida os insights e o prompt, e mostra a causa do erro', async () => {
    let fail = false;
    stub((call) => {
      if (call.path.endsWith('/strategy/hooks') && call.method === 'GET') return json(HOOKS);
      if (call.path.endsWith('/apply-directive'))
        return fail ? json({ title: 'Sem versão ativa do prompt' }, 409) : json({ version: 2 });
      return undefined;
    });
    const { spy } = mount(<HooksTab />, '/p/canal/strategy/hooks', '/p/:slug/strategy/hooks');
    const user = userEvent.setup();
    const button = await screen.findByRole('button', { name: /Usar como diretriz: Pergunta/ });
    await user.click(button);
    await waitFor(() => {
      const keys = spy.mock.calls.map((c) => JSON.stringify(c[0]?.queryKey ?? null));
      expect(keys.some((k) => k.includes('/insights'))).toBe(true);
    });
    expect(spy.mock.calls.some((c) => typeof c[0]?.predicate === 'function')).toBe(true);
    expect(await screen.findByRole('status')).toHaveTextContent('ganchos do tipo pergunta');

    fail = true;
    await user.click(button);
    expect(await screen.findByRole('alert')).toHaveTextContent('Sem versão ativa do prompt');
  });

  it('usa h2 para o título da aba', async () => {
    stub((call) => (call.path.endsWith('/strategy/hooks') ? json(HOOKS) : undefined));
    mount(<HooksTab />, '/p/canal/strategy/hooks', '/p/:slug/strategy/hooks');
    expect(await screen.findByRole('heading', { level: 2 })).toBeInTheDocument();
  });
});

const LINK = {
  id: 'l1',
  name: 'Livro',
  url: 'https://exemplo.com',
  network: 'x',
  tags: [],
  disclosure_text: 'Afiliado.',
  is_active: true,
  clicks: null,
  created_at: '2026-11-24T12:00:00Z',
};
function report(verifiedOn: string | null) {
  return {
    thresholds: {
      subscribers: 1000,
      watch_hours_12m: 4000,
      shorts_views_90d: 10000000,
      verified_on: verifiedOn,
      verification_status: 'pendente',
    },
    collected_on: null,
    subscribers: null,
    watch_hours_12m: null,
    estimate_notice: 'x',
    progress: null,
    plan: 'Plano.',
    links: [LINK],
  };
}

describe('MonetizationTab', () => {
  it('formata a data conferida em pt-BR e trata "não conferido"', async () => {
    expect(verifiedDate('2026-11-24')).toBe('24/11/2026');
    expect(verifiedDate(null)).toBe('ainda não conferido');
    expect(verifiedDate('pendente')).toBe('ainda não conferido');
    stub((call) => (call.path.endsWith('/monetization') ? json(report('2026-11-24')) : undefined));
    mount(<MonetizationTab />, '/p/canal/strategy/monetization', '/p/:slug/strategy/monetization');
    expect(await screen.findByText(/conferidos em 24\/11\/2026/)).toBeInTheDocument();
  });

  it('desativa e exclui links (PATCH/DELETE) e avisa por toast', async () => {
    const calls = stub((call) => {
      if (call.path.endsWith('/monetization') && call.method === 'GET') return json(report(null));
      if (call.path.endsWith('/links/l1') && call.method === 'PATCH')
        return json({ ...LINK, is_active: false });
      if (call.path.endsWith('/links/l1') && call.method === 'DELETE')
        return new Response(null, { status: 204 });
      return undefined;
    });
    mount(<MonetizationTab />, '/p/canal/strategy/monetization', '/p/:slug/strategy/monetization');
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Desativar: Livro' }));
    await waitFor(() => {
      expect(calls.find((c) => c.method === 'PATCH')?.body).toEqual({ is_active: false });
    });
    expect(await screen.findByText('Link desativado.')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Excluir: Livro' }));
    await user.click(
      within(await screen.findByRole('dialog')).getByRole('button', { name: 'Excluir' }),
    );
    await waitFor(() => {
      expect(calls.some((c) => c.method === 'DELETE')).toBe(true);
    });
  });

  it('coleta: invalida o relatório e mostra a causa quando falha', async () => {
    let fail = false;
    stub((call) => {
      if (call.path.endsWith('/monetization') && call.method === 'GET') return json(report(null));
      if (call.path.endsWith('/actions/collect'))
        return fail ? json({ title: 'Conta do YouTube desconectada' }, 409) : json({ job_id: 'j' });
      return undefined;
    });
    const { spy } = mount(
      <MonetizationTab />,
      '/p/canal/strategy/monetization',
      '/p/:slug/strategy/monetization',
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Coletar agora' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Coleta enfileirada');
    expect(spy).toHaveBeenCalled();
    fail = true;
    await user.click(screen.getByRole('button', { name: 'Coletar agora' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Conta do YouTube desconectada');
  });

  it('campos obrigatórios apontam para a dica com aria-describedby', async () => {
    stub((call) => (call.path.endsWith('/monetization') ? json(report(null)) : undefined));
    mount(<MonetizationTab />, '/p/canal/strategy/monetization', '/p/:slug/strategy/monetization');
    const input = await screen.findByLabelText(/Aviso de divulgação/);
    expect(input).toHaveAttribute('aria-required', 'true');
    const hintId = input.getAttribute('aria-describedby') ?? '';
    expect(document.getElementById(hintId.split(' ')[0] ?? '')).not.toBeNull();
  });
});

describe('KeywordsTab', () => {
  it('filtra os jobs pelo projeto e não dispara busca duplicada', async () => {
    const calls = stub((call) => {
      if (call.path.endsWith('/strategy/keywords') && call.method === 'GET')
        return json({
          report_id: null,
          seed: '',
          created_at: null,
          youtube_suggest: false,
          warnings: [],
          items: [],
        });
      if (call.path.endsWith('/actions/search')) return json({ job_id: 'j1' });
      if (call.path === '/api/v1/jobs') return json({ items: [], next_cursor: null });
      return undefined;
    });
    mount(<KeywordsTab />, '/p/canal/strategy', '/p/:slug/strategy');
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Tema'), 'sono profundo{Enter}');
    await waitFor(() => {
      expect(calls.filter((c) => c.path.endsWith('/actions/search'))).toHaveLength(1);
    });
    expect(calls.some((c) => c.path === '/api/v1/jobs' && c.search.includes('project_id=p1'))).toBe(
      true,
    );
  });
});

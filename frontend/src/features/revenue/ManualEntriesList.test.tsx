import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
import { urlOf } from '@/lib/text';

import RevenuePage from './RevenuePage';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal', timezone: 'America/Sao_Paulo' };
const ENTRIES = '/api/v1/projects/p1/revenue/entries';
const SUMMARY = {
  start: '2026-11-01',
  end: '2026-11-24',
  revenue_usd: '50.00',
  estimated_usd: '0.00',
  estimated_share_pct: '0',
  cost_usd: '0.00',
  margin_usd: '50.00',
  margin_pct: '100',
  rpm: null,
  cpm_avg: null,
  views: 0,
  videos_published: 0,
  revenue_per_video_usd: null,
  monetized: true,
  unconverted_count: 0,
};

function entry(id: string, extra: Record<string, unknown> = {}) {
  return {
    id,
    source: 'manual',
    stream: 'affiliate',
    occurred_on: '2026-11-06',
    amount: '250.0000',
    currency: 'BRL',
    amount_usd: '50.0000',
    fx_rate: '5.0000',
    is_estimated: false,
    monetization_link_id: 'l1',
    publication_id: 'pub1',
    note: '',
    created_at: '2026-11-06T10:00:00Z',
    ...extra,
  };
}

interface Call {
  method: string;
  path: string;
  search: string;
  body: unknown;
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface Options {
  pages?: { items: unknown[]; next_cursor: string | null }[];
  patchStatus?: number;
  deleteStatus?: number;
}

function stubApi(options: Options = {}) {
  const calls: Call[] = [];
  const pages = options.pages ?? [{ items: [entry('e1')], next_cursor: null }];
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw =
      input instanceof Request
        ? await input.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
    const url = new URL(urlOf(input), 'http://localhost');
    const path = url.pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    calls.push({
      method,
      path,
      search: url.search,
      body: raw === '' ? undefined : (JSON.parse(raw) as unknown),
    });
    if (path === '/api/v1/projects') return json({ items: [PROJECT], next_cursor: null });
    if (path === ENTRIES && method === 'GET') {
      const cursor = url.searchParams.get('cursor');
      return json(cursor === 'c2' ? pages[1] : pages[0]);
    }
    if (path === `${ENTRIES}/e1` && method === 'PATCH') {
      return options.patchStatus && options.patchStatus >= 400
        ? json({ title: 'Lançamento duplicado', detail: 'Já existe um lançamento neste dia.' }, 409)
        : json(entry('e1'));
    }
    if (path === `${ENTRIES}/e1` && method === 'DELETE') {
      return options.deleteStatus && options.deleteStatus >= 400
        ? json({ title: 'Lançamento importado', detail: 'só lançamentos manuais' }, 409)
        : new Response(null, { status: 204 });
    }
    if (path.endsWith('/revenue/summary')) return json(SUMMARY);
    if (path.endsWith('/revenue/series')) {
      return json({
        group: 'source',
        keys: ['manual'],
        days: [{ day: '2026-11-06', total_usd: '50.00', values: { manual: '50.00' } }],
      });
    }
    if (path.endsWith('/revenue/monthly')) return json({ months: [] });
    if (path.endsWith('/revenue/by-video')) return json({ items: [] });
    if (path.endsWith('/settings/revenue')) {
      return json({
        namespace: 'revenue',
        values: { display_currency: 'USD', default_fx_rate: null },
        origins: {},
      });
    }
    if (path.endsWith('/monetization/links')) {
      return json([{ id: 'l1', name: 'Link A', url: 'https://x', network: 'n', tags: [] }]);
    }
    if (path.endsWith('/publications')) {
      return json({
        items: [{ id: 'pub1', title: 'Meu vídeo', platform: 'youtube' }],
        next_cursor: null,
      });
    }
    return json({ items: [], next_cursor: null });
  });
  return calls;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={['/p/canal/revenue']}>
          <Routes>
            <Route path="/p/:slug/revenue" element={<RevenuePage />} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

/** O botão de confirmar do diálogo é o último "Excluir" da tela. */
function confirmButton(): HTMLElement {
  const buttons = screen.getAllByRole('button', { name: 'Excluir' });
  const last = buttons[buttons.length - 1];
  if (!last) throw new Error('botão de confirmar não encontrado');
  return last;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('Lançamentos manuais', () => {
  it('lista só os manuais, com valor original, data, tipo, link e vídeo', async () => {
    const calls = stubApi();
    const { container } = renderPage();
    expect((await screen.findAllByText(/R\$\s250,00/)).length).toBeGreaterThan(0);
    expect(screen.getByText('Link: Link A')).toBeInTheDocument();
    expect(screen.getByText('Vídeo: Meu vídeo')).toBeInTheDocument();
    const listCall = calls.find((call) => call.path === ENTRIES && call.method === 'GET');
    expect(listCall?.search).toContain('source=manual');
    expect(await axe(container)).toHaveNoViolations();
  });

  it('carrega mais com o cursor', async () => {
    const calls = stubApi({
      pages: [
        { items: [entry('e1')], next_cursor: 'c2' },
        { items: [entry('e2', { amount: '99.0000' })], next_cursor: null },
      ],
    });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Carregar mais' }));
    expect((await screen.findAllByText(/R\$\s99,00/)).length).toBeGreaterThan(0);
    expect(calls.some((call) => call.path === ENTRIES && call.search.includes('cursor=c2'))).toBe(
      true,
    );
    expect(screen.queryByRole('button', { name: 'Carregar mais' })).not.toBeInTheDocument();
  });

  it('editar envia PATCH só com os campos alterados', async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Editar/ }));
    expect(await screen.findByText('Editar lançamento')).toBeInTheDocument();
    const amount = screen.getByLabelText('Valor');
    expect(amount).toHaveValue('250');
    await user.clear(amount);
    await user.type(amount, '300,50');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    await waitFor(() => {
      expect(calls.some((call) => call.method === 'PATCH')).toBe(true);
    });
    const patch = calls.find((call) => call.method === 'PATCH');
    expect(patch?.path).toBe(`${ENTRIES}/e1`);
    expect(patch?.body).toEqual({ amount: '300.50' });
    expect(await screen.findByText('Lançamento salvo.')).toBeInTheDocument();
    // O painel e a lista são refeitos.
    await waitFor(() => {
      expect(
        calls.filter((call) => call.path === ENTRIES && call.method === 'GET').length,
      ).toBeGreaterThan(1);
    });
  });

  it('mostra a causa do erro do servidor ao editar', async () => {
    stubApi({ patchStatus: 409 });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Editar/ }));
    const amount = await screen.findByLabelText('Valor');
    await user.clear(amount);
    await user.type(amount, '10');
    await user.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Já existe um lançamento');
  });

  it('excluir pede confirmação e envia DELETE', async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Excluir/ }));
    expect(calls.some((call) => call.method === 'DELETE')).toBe(false);
    const dialog = await screen.findByRole('dialog', { name: 'Excluir lançamento?' });
    expect(dialog).toBeInTheDocument();
    await user.click(confirmButton());
    await waitFor(() => {
      expect(calls.some((call) => call.method === 'DELETE')).toBe(true);
    });
    expect(calls.find((call) => call.method === 'DELETE')?.path).toBe(`${ENTRIES}/e1`);
    expect(await screen.findByText('Lançamento excluído.')).toBeInTheDocument();
  });

  it('cancelar a confirmação não exclui', async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Excluir/ }));
    await user.click(await screen.findByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('dialog', { name: 'Excluir lançamento?' })).not.toBeInTheDocument();
    expect(calls.some((call) => call.method === 'DELETE')).toBe(false);
  });

  it('mostra a causa do erro do servidor ao excluir', async () => {
    stubApi({ deleteStatus: 409 });
    renderPage();
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: /^Excluir/ }));
    await user.click(confirmButton());
    expect(await screen.findByRole('alert')).toHaveTextContent('só lançamentos manuais');
  });
});

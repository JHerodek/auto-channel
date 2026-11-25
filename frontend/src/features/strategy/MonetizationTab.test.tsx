import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
import MonetizationTab from '@/features/strategy/MonetizationTab';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal' };
const LINK = {
  id: 'l1',
  name: 'Livro de sono',
  url: 'https://exemplo.com/livro',
  network: 'amazon',
  tags: [],
  disclosure_text: 'Contém links de afiliado.',
  is_active: true,
  clicks: null,
  created_at: '2026-11-24T12:00:00Z',
};
const REPORT = {
  thresholds: {
    subscribers: 1000,
    watch_hours_12m: 4000,
    shorts_views_90d: 10000000,
    verified_on: '2026-11-24',
    verification_status: 'pendente: conferência na página oficial do YPP',
  },
  collected_on: '2026-11-24',
  subscribers: 640,
  watch_hours_12m: 1900,
  estimate_notice: 'estimativa',
  progress: {
    pct_subscribers: 64,
    pct_hours: 47.5,
    pct_shorts: null,
    eligible_long: false,
    eligible_shorts: null,
    eta_days: 392,
  },
  plan: 'Mantenha a frequência.',
  links: [LINK],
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

/** fetch falso: devolve o estágio e registra cada chamada feita pela tela (sem rede). */
function stubApi(linkStatus = 201, report: unknown = REPORT, patchStatus = 200) {
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw =
      input instanceof Request
        ? await input.clone().text()
        : typeof init?.body === 'string'
          ? init.body
          : '';
    const path = new URL(urlOf(input), 'http://localhost').pathname;
    const method = (
      input instanceof Request ? input.method : (init?.method ?? 'GET')
    ).toUpperCase();
    const body: unknown = raw === '' ? undefined : (JSON.parse(raw) as unknown);
    calls.push({ method, path, body });
    if (path === '/api/v1/projects') return json({ items: [PROJECT], next_cursor: null });
    if (path === '/api/v1/projects/p1/monetization' && method === 'GET') return json(report);
    if (path === '/api/v1/projects/p1/monetization/links' && method === 'POST') {
      return linkStatus === 201 ? json(LINK, 201) : json({ code: 'validation' }, linkStatus);
    }
    if (path === '/api/v1/projects/p1/monetization/links/l1' && method === 'PATCH') {
      return patchStatus === 200
        ? json({ ...LINK, name: 'Livro novo' })
        : json({ code: 'link.invalid', title: 'Link recusado pelo servidor.' }, patchStatus);
    }
    if (path === '/api/v1/projects/p1/monetization/actions/collect') {
      return json({ job_id: 'j1' }, 202);
    }
    return json({ code: 'not_found' }, 404);
  });
  return calls;
}

function renderTab() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={['/p/canal/strategy/monetization']}>
          <Routes>
            <Route path="/p/:slug/strategy/monetization" element={<MonetizationTab />} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('MonetizationTab', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows the estimate notice and the YPP progress as labelled progress bars', async () => {
    stubApi();
    renderTab();

    expect(await screen.findByRole('note')).toHaveTextContent('estimativas');
    const subs = await screen.findByRole('progressbar', { name: 'Inscritos' });
    expect(subs).toHaveAttribute('aria-valuenow', '64');
    const hours = screen.getByRole('progressbar', { name: 'Horas de exibição pública' });
    expect(hours).toHaveAttribute('aria-valuenow', '48');
    expect(screen.getByText(/392 dias/)).toBeInTheDocument();
  });

  it('explains hidden subscribers instead of showing a 0% bar', async () => {
    stubApi(201, {
      ...REPORT,
      subscribers: null,
      progress: { ...REPORT.progress, pct_subscribers: null, subscribers_hidden: true },
    });
    renderTab();

    expect(await screen.findByText(/Inscritos ocultos/)).toBeInTheDocument();
    expect(screen.queryByRole('progressbar', { name: 'Inscritos' })).not.toBeInTheDocument();
    expect(screen.getByRole('progressbar', { name: 'Horas de exibição pública' })).toBeVisible();
  });

  it('says Shorts were not collected and shows the pending verification', async () => {
    stubApi();
    renderTab();

    expect(await screen.findByText(/Shorts não coletadas/)).toBeInTheDocument();
    expect(screen.getByText(/conferência na página oficial do YPP está pendente/)).toBeVisible();
  });

  it('lists the affiliate links with their disclosure', async () => {
    stubApi();
    renderTab();

    const table = await screen.findByRole('table');
    expect(within(table).getByText('Livro de sono')).toBeInTheDocument();
    expect(within(table).getByText('Contém links de afiliado.')).toBeInTheDocument();
  });

  it('asks the user to add a disclosure before saving a link (it is required)', async () => {
    const calls = stubApi(422);
    renderTab();
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText(/Nome/), 'Curso');
    await user.type(screen.getByLabelText(/URL/), 'https://exemplo.com/curso');
    await user.type(screen.getByLabelText(/Aviso de divulgação/), 'Tenho comissão.');
    await user.click(screen.getByRole('button', { name: 'Salvar link' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('aviso de divulgação');
    const post = calls.find((call) => call.method === 'POST');
    expect(post?.body).toMatchObject({
      name: 'Curso',
      url: 'https://exemplo.com/curso',
      disclosure_text: 'Tenho comissão.',
    });
  });

  it('queues a collection job when the user asks for one', async () => {
    const calls = stubApi();
    renderTab();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Coletar agora' }));

    expect(await screen.findByRole('status')).toHaveTextContent('Coleta enfileirada');
    await waitFor(() => {
      expect(calls.some((call) => call.path.endsWith('/actions/collect'))).toBe(true);
    });
  });

  it('edits a link and sends a PATCH with the changed fields', async () => {
    const calls = stubApi();
    renderTab();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Editar: Livro de sono' }));
    const form = screen.getByRole('form', { name: 'Editar link de afiliado' });
    const name = within(form).getByLabelText(/Nome/);
    await user.clear(name);
    await user.type(name, 'Livro novo');
    await user.type(within(form).getByLabelText(/Tags/), 'sono, bebê');
    await user.click(within(form).getByRole('button', { name: 'Salvar alterações' }));

    await waitFor(() => {
      expect(calls.some((call) => call.method === 'PATCH')).toBe(true);
    });
    const patch = calls.find((call) => call.method === 'PATCH');
    expect(patch?.path).toBe('/api/v1/projects/p1/monetization/links/l1');
    expect(patch?.body).toMatchObject({
      name: 'Livro novo',
      url: 'https://exemplo.com/livro',
      network: 'amazon',
      tags: ['sono', 'bebê'],
      disclosure_text: 'Contém links de afiliado.',
    });
    expect(await screen.findByText('Link salvo.')).toBeInTheDocument();
    expect(screen.queryByRole('form', { name: 'Editar link de afiliado' })).not.toBeInTheDocument();
  });

  it('refuses an http:// URL when editing and does not call the server', async () => {
    const calls = stubApi();
    renderTab();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Editar: Livro de sono' }));
    const form = screen.getByRole('form', { name: 'Editar link de afiliado' });
    const url = within(form).getByLabelText(/URL/);
    await user.clear(url);
    await user.type(url, 'http://exemplo.com/livro');
    await user.click(within(form).getByRole('button', { name: 'Salvar alterações' }));

    expect(await within(form).findByRole('alert')).toHaveTextContent('https://');
    expect(calls.some((call) => call.method === 'PATCH')).toBe(false);
  });

  it('shows the server cause when the edit fails', async () => {
    stubApi(201, REPORT, 422);
    renderTab();
    const user = userEvent.setup();

    await user.click(await screen.findByRole('button', { name: 'Editar: Livro de sono' }));
    const form = screen.getByRole('form', { name: 'Editar link de afiliado' });
    await user.click(within(form).getByRole('button', { name: 'Salvar alterações' }));

    expect(await within(form).findByRole('alert')).toHaveTextContent(
      'Link recusado pelo servidor.',
    );
  });
});

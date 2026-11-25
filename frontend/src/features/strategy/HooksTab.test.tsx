import { urlOf } from '@/lib/text';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
import HooksTab from '@/features/strategy/HooksTab';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal' };
const REPORT = {
  min_samples: 3,
  sample_size: 5,
  types: [
    {
      hook_type: 'question',
      sample_size: 3,
      enough_data: true,
      mean_avg_view_pct: 0.52,
      mean_retention_15s: 0.61,
    },
    {
      hook_type: 'statistic',
      sample_size: 2,
      enough_data: false,
      mean_avg_view_pct: null,
      mean_retention_15s: null,
    },
    {
      hook_type: 'story',
      sample_size: 0,
      enough_data: false,
      mean_avg_view_pct: null,
      mean_retention_15s: null,
    },
    {
      hook_type: 'claim',
      sample_size: 0,
      enough_data: false,
      mean_avg_view_pct: null,
      mean_retention_15s: null,
    },
  ],
  examples: [{ text: 'Você já acordou cansado?', hook_type: 'question', avg_view_pct: 0.56 }],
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

/** fetch falso: devolve o relatório de ganchos e registra cada chamada feita pela tela. */
function stubApi(applyStatus = 200) {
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
    if (path === '/api/v1/projects/p1/strategy/hooks' && method === 'GET') return json(REPORT);
    if (path === '/api/v1/projects/p1/strategy/hooks/actions/apply-directive') {
      return applyStatus === 200
        ? json({ template_id: 't1', version: 2 })
        : json({ code: 'internal' }, applyStatus);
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
        <MemoryRouter initialEntries={['/p/canal/strategy/hooks']}>
          <Routes>
            <Route path="/p/:slug/strategy/hooks" element={<HooksTab />} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe('HooksTab', () => {
  beforeEach(() => {
    vi.unstubAllGlobals();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('shows the measured means for a type with enough videos and hides the rest', async () => {
    stubApi();
    renderTab();

    const questionRow = (await screen.findByRole('rowheader', { name: 'Pergunta' })).closest('tr');
    expect(questionRow).not.toBeNull();
    expect(within(questionRow as HTMLElement).getByText('52%')).toBeInTheDocument();
    expect(within(questionRow as HTMLElement).getByText('61%')).toBeInTheDocument();

    const statisticRow = screen.getByRole('rowheader', { name: 'Estatística' }).closest('tr');
    expect(
      within(statisticRow as HTMLElement).getByText('Poucos dados (2 de 3)'),
    ).toBeInTheDocument();
  });

  it('lists the best real hook examples', async () => {
    stubApi();
    renderTab();
    expect(await screen.findByText('“Você já acordou cansado?”')).toBeInTheDocument();
  });

  it('"Usar como diretriz" sends the type and confirms the new template version', async () => {
    const calls = stubApi();
    renderTab();
    const user = userEvent.setup();

    const questionRow = (await screen.findByRole('rowheader', { name: 'Pergunta' })).closest('tr');
    await user.click(
      within(questionRow as HTMLElement).getByRole('button', { name: /^Usar como diretriz/ }),
    );

    await waitFor(() =>
      expect(screen.getByRole('status')).toHaveTextContent('ganchos do tipo pergunta'),
    );
    const post = calls.find((call) => call.method === 'POST');
    expect(post?.path).toBe('/api/v1/projects/p1/strategy/hooks/actions/apply-directive');
    expect(post?.body).toEqual({ hook_type: 'question' });
  });

  it('disables the directive button for types with too few videos', async () => {
    stubApi();
    renderTab();
    const statisticRow = (await screen.findByRole('rowheader', { name: 'Estatística' })).closest(
      'tr',
    );
    expect(
      within(statisticRow as HTMLElement).getByRole('button', { name: /^Usar como diretriz/ }),
    ).toBeDisabled();
  });

  it('shows an alert when applying the directive fails', async () => {
    stubApi(500);
    renderTab();
    const user = userEvent.setup();
    const questionRow = (await screen.findByRole('rowheader', { name: 'Pergunta' })).closest('tr');
    await user.click(
      within(questionRow as HTMLElement).getByRole('button', { name: /^Usar como diretriz/ }),
    );
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Não foi possível aplicar a diretriz do gancho pergunta.',
    );
  });
});

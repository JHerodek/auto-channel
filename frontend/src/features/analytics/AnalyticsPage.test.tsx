import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import AnalyticsPage, { rangeDates } from '@/features/analytics/AnalyticsPage';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal' };
const SUMMARY = {
  views: 112,
  watch_time_min: 300,
  avg_view_pct: 0.42,
  subs_gained: 4,
  ctr: 0.05,
  deltas: { views_pct: 12, watch_time_min_pct: null, avg_view_pct_pct: -3, subs_gained_pct: null },
  estimated: true,
  from_date: '2026-11-15',
  to_date: '2026-11-28',
};

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

/** fetch falso: registra as URLs pedidas pela tela e responde o mínimo para renderizar. */
function stubFetch(): URL[] {
  const urls: URL[] = [];
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const raw = input instanceof Request ? input.url : String(input);
      const url = new URL(raw, 'http://localhost');
      urls.push(url);
      const path = url.pathname;
      if (path === '/api/v1/projects') return json({ items: [PROJECT], next_cursor: null });
      if (path.endsWith('/analytics/summary')) return json(SUMMARY);
      if (path.endsWith('/analytics/series')) return json([{ date: '2026-11-20', value: 112 }]);
      if (path.endsWith('/analytics/publications')) return json({ items: [], next_cursor: null });
      if (path.endsWith('/insights')) return json([]);
      return json({ items: [], next_cursor: null });
    }),
  );
  return urls;
}

function renderPage(initial = '/p/canal/analytics') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}>
        <Routes>
          <Route path="/p/:slug/analytics" element={<AnalyticsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('rangeDates', () => {
  it('conta o dia de hoje: 7 dias terminam hoje e começam 6 dias antes', () => {
    const today = new Date('2026-11-28T12:00:00Z');
    expect(rangeDates('7d', today)).toEqual({ from: '2026-11-22', to: '2026-11-28' });
  });
});

describe('AnalyticsPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mostra os indicadores com a variação e rotula as métricas como estimativa', async () => {
    stubFetch();
    renderPage();
    expect(await screen.findByText('+12%')).toBeInTheDocument();
    expect(screen.getByText('−3%')).toBeInTheDocument();
    expect(screen.getAllByText('estimativa').length).toBeGreaterThan(0);
  });

  it('trocar o período refaz as consultas com o intervalo novo', async () => {
    const urls = stubFetch();
    renderPage();
    await screen.findByText('+12%');
    await userEvent.click(screen.getByRole('button', { name: '7 dias' }));
    await waitFor(() => {
      expect(
        urls.some(
          (url) =>
            url.pathname.endsWith('/analytics/summary') &&
            url.searchParams.get('from') === rangeDates('7d').from,
        ),
      ).toBe(true);
    });
  });
});

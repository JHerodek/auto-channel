import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import AnalyticsPage from './AnalyticsPage';
import { rangeDates } from './range';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal', timezone: 'America/Sao_Paulo' };

const SUMMARY = {
  period: { from: '2026-11-08', to: '2026-11-14' },
  publications: 1,
  views: 112,
  watch_time_min: 600,
  avg_view_pct: 41.5,
  subs_gained: 3,
  ctr: 0.05,
  deltas: {
    views_pct: 12,
    watch_time_min_pct: -3.5,
    subs_gained_pct: null,
    avg_view_pct_pct: null,
    ctr_pct: null,
  },
};

const PUBLICATIONS = {
  items: [
    {
      publication_id: 'pub-1',
      production_id: 'prod-1',
      title: 'Sono profundo',
      published_at: '2026-11-10T12:00:00Z',
      window: 'd7',
      views: 112,
      watch_time_min: 10,
      avg_view_pct: 41.5,
      subs_gained: 3,
      impressions: 1000,
      ctr: 0.05,
    },
  ],
  total: 1,
  limit: 50,
  offset: 0,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

/** Fake do backend: as consultas do Analytics devolvem `analytics`; o resto, 404. */
function stubApi(analytics: { summary: unknown; publications: unknown }) {
  const requested: URL[] = [];
  vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
    const url = new URL(urlOf(input), 'http://localhost');
    requested.push(url);
    if (url.pathname === '/api/v1/projects')
      return Promise.resolve(json({ items: [PROJECT], next_cursor: null }));
    if (url.pathname.endsWith('/analytics/summary'))
      return Promise.resolve(json(analytics.summary));
    if (url.pathname.endsWith('/analytics/series')) {
      return Promise.resolve(json([{ date: '2026-11-10', value: 112 }]));
    }
    if (url.pathname.endsWith('/analytics/publications')) {
      return Promise.resolve(json(analytics.publications));
    }
    return Promise.resolve(json({ code: 'not_found' }, 404));
  });
  return requested;
}

function renderPage(entry: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route path="/p/:slug/analytics" element={<AnalyticsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('AnalyticsPage', () => {
  it('mostra cartões com delta negativo em cor de perigo e a tabela de vídeos', async () => {
    stubApi({ summary: SUMMARY, publications: PUBLICATIONS });
    renderPage('/p/canal/analytics?range=7d');

    expect(await screen.findByRole('heading', { name: 'Visualizações' })).toBeInTheDocument();
    const watch = screen.getByRole('region', { name: 'Horas assistidas' });
    expect(within(watch).getByText(/3,5%/)).toBeInTheDocument();
    expect(screen.getAllByText('Sono profundo').length).toBeGreaterThan(0);
  });

  it('troca o período pela URL e refaz as consultas com from e to certos', async () => {
    const requested = stubApi({ summary: SUMMARY, publications: PUBLICATIONS });
    renderPage('/p/canal/analytics?range=28d');
    await screen.findByRole('heading', { name: 'Visualizações' });

    await userEvent.click(screen.getByRole('button', { name: '7 dias' }));

    const expected = rangeDates('7d', new Date());
    await vi.waitFor(() => {
      const summaryCalls = requested.filter((url) => url.pathname.endsWith('/analytics/summary'));
      const last = summaryCalls.at(-1);
      expect(last?.searchParams.get('from')).toBe(expected.from);
      expect(last?.searchParams.get('to')).toBe(expected.to);
    });
    expect(screen.getByRole('button', { name: '7 dias' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('sem publicações mostra o estado vazio com o prazo de dados', async () => {
    stubApi({
      summary: { ...SUMMARY, publications: 0, views: 0 },
      publications: { items: [], total: 0, limit: 50, offset: 0 },
    });
    renderPage('/p/canal/analytics');

    expect(
      await screen.findByText('Os dados chegam 2 dias após a publicação.'),
    ).toBeInTheDocument();
  });

  it('a página carregada não tem violações de acessibilidade', async () => {
    stubApi({ summary: SUMMARY, publications: PUBLICATIONS });
    const { container } = renderPage('/p/canal/analytics?range=7d');
    await screen.findByRole('heading', { name: 'Visualizações' });

    expect(await axe(container)).toHaveNoViolations();
  });
});

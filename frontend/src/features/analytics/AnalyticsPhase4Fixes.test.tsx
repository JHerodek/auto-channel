import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import AnalyticsPage, { rangeDates } from '@/features/analytics/AnalyticsPage';
import { urlOf } from '@/lib/text';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal', timezone: 'America/Sao_Paulo' };
const SUMMARY = {
  views: 10,
  watch_time_min: 3,
  avg_view_pct: 0.4,
  subs_gained: 1,
  ctr: 0.05,
  deltas: {
    views_pct: null,
    watch_time_min_pct: null,
    avg_view_pct_pct: null,
    subs_gained_pct: null,
  },
  estimated: true,
  from_date: '2026-11-01',
  to_date: '2026-11-28',
};

function row(id: string, production: string, views: number) {
  return {
    publication_id: id,
    production_id: production,
    external_id: `yt-${id}`,
    title: `Título ${id}`,
    published_on: '2026-11-20',
    views,
    avg_view_pct: 0.4,
    ctr: 0.05,
    window: '28d',
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface Options {
  failSeries?: boolean;
  publications?: unknown[];
  series?: unknown[];
  projects?: unknown[];
}

function stub(options: Options = {}) {
  const urls: URL[] = [];
  const rows = options.publications ?? [row('a', 'prod-a', 5), row('b', 'prod-b', 500)];
  vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
    const url = new URL(urlOf(input), 'http://localhost');
    urls.push(url);
    const path = url.pathname;
    if (path === '/api/v1/projects')
      return json({ items: options.projects ?? [PROJECT], next_cursor: null });
    if (path.endsWith('/analytics/summary')) return json(SUMMARY);
    if (path.endsWith('/analytics/series')) {
      if (options.failSeries) return json({ title: 'Falha' }, 500);
      return json(options.series ?? [{ date: '2026-11-20', value: 5 }]);
    }
    if (path.endsWith('/analytics/publications')) {
      const sort = url.searchParams.get('sort');
      const sorted = [...rows] as { views: number }[];
      if (sort === 'views') sorted.sort((a, b) => b.views - a.views);
      else sorted.reverse();
      return json({ items: sorted, next_cursor: null });
    }
    if (path.includes('/retention'))
      return json({
        curve: [1, 0.8, 0.5],
        markers: [{ scene_id: 's1', index: 1, start_ratio: 0, narration: 'abertura' }],
        drops: [
          {
            scene_id: 's1',
            index: 1,
            start_ratio: 0,
            end_ratio: 0.5,
            retention_at_start: 1,
            retention_at_end: 0.8,
            drop: 0.2,
          },
        ],
        estimated: true,
      });
    if (path.endsWith('/insights')) return json([]);
    return json({ items: [], next_cursor: null });
  });
  return urls;
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/p/canal/analytics']}>
        <Routes>
          <Route path="/p/:slug/analytics" element={<AnalyticsPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe('AnalyticsPage (correções da validação)', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('mantém o vídeo da retenção ao reordenar a tabela e mostra o título do vídeo no cabeçalho', async () => {
    const urls = stub();
    renderPage();
    const heading = await screen.findByRole('heading', {
      name: /Retenção do vídeo mais visto: Título b \(yt-b\)/,
    });
    expect(heading).toBeInTheDocument();
    await userEvent.click(await screen.findByRole('button', { name: /Retenção média/ }));
    await waitFor(() => {
      expect(urls.some((url) => url.searchParams.get('sort') === 'avg_view_pct')).toBe(true);
    });
    expect(
      screen.getByRole('heading', { name: /Retenção do vídeo mais visto: Título b \(yt-b\)/ }),
    ).toBeInTheDocument();
    expect(screen.getAllByText('Título b').length).toBeGreaterThan(0);
    const retentionCalls = urls.filter((url) => url.pathname.includes('/retention'));
    expect(retentionCalls.every((url) => url.pathname.includes('prod-b'))).toBe(true);
  });

  it('mostra erro com "Tentar de novo" quando a série falha, sem esconder o resto', async () => {
    stub({ failSeries: true });
    renderPage();
    expect(
      await screen.findByText('Não foi possível carregar as visualizações por dia.'),
    ).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
  });

  it('avisa quando a série de visualizações está vazia', async () => {
    stub({ series: [] });
    renderPage();
    expect(
      await screen.findByText('Sem visualizações registradas neste período.'),
    ).toBeInTheDocument();
  });

  it('mostra "Projeto não encontrado" para uma slug inexistente', async () => {
    stub({ projects: [] });
    renderPage();
    expect(await screen.findByText('Projeto não encontrado.')).toBeInTheDocument();
  });

  it('mostra um esqueleto enquanto carrega, não zeros', () => {
    stub();
    renderPage();
    expect(screen.getAllByRole('status').length).toBeGreaterThan(0);
    expect(screen.queryByText('0')).not.toBeInTheDocument();
  });

  it('usa o fuso do projeto no período (hoje em Brasília ainda é o dia anterior ao UTC)', () => {
    const now = new Date('2026-11-29T01:00:00Z');
    expect(rangeDates('7d', now, 'UTC').to).toBe('2026-11-29');
    expect(rangeDates('7d', now, 'America/Sao_Paulo')).toEqual({
      from: '2026-11-22',
      to: '2026-11-28',
    });
  });
});

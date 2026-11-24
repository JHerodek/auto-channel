import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import RevenuePage from './RevenuePage';

const PROJECT = { id: 'p1', name: 'Canal', slug: 'canal', timezone: 'America/Sao_Paulo' };

const SUMMARY = {
  start: '2026-11-01',
  end: '2026-11-24',
  revenue_usd: '51.10',
  estimated_usd: '1.10',
  estimated_share_pct: '2.2',
  cost_usd: '12.00',
  margin_usd: '39.10',
  margin_pct: '76.5',
  rpm: '25.55',
  cpm_avg: null,
  views: 2000,
  videos_published: 1,
  revenue_per_video_usd: '51.10',
  monetized: true,
  unconverted_count: 0,
};

const SERIES = {
  group: 'source',
  keys: ['studio_csv', 'manual'],
  days: [
    { day: '2026-11-05', total_usd: '1.10', values: { studio_csv: '1.10' } },
    { day: '2026-11-06', total_usd: '50.00', values: { manual: '50.00' } },
  ],
};

const MONTHLY = {
  months: [{ month: '2026-11', revenue_usd: '51.10', cost_usd: '12.00', margin_usd: '39.10' }],
};

const BY_VIDEO = {
  items: [
    { publication_id: null, label: 'Canal (sem vídeo)', revenue_usd: '1.10', views: 0, rpm: null },
  ],
};

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

interface Data {
  summary?: unknown;
  series?: unknown;
  monthly?: unknown;
  byVideo?: unknown;
}

/** fetch falso com as respostas do painel; o SSE não é usado nestes testes. */
function stubRevenue(data: Data = {}) {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://localhost').pathname;
      if (path === '/api/v1/projects') return json({ items: [PROJECT], next_cursor: null });
      if (path.endsWith('/revenue/summary')) return json(data.summary ?? SUMMARY);
      if (path.endsWith('/revenue/series')) return json(data.series ?? SERIES);
      if (path.endsWith('/revenue/monthly')) return json(data.monthly ?? MONTHLY);
      if (path.endsWith('/revenue/by-video')) return json(data.byVideo ?? BY_VIDEO);
      if (path.endsWith('/monetization/links')) return json([]);
      return json({ items: [], next_cursor: null });
    }),
  );
}

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/p/canal/revenue']}>
        <Routes>
          <Route path="/p/:slug/revenue" element={<RevenuePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>
  );
  return render(tree);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('RevenuePage', () => {
  it('avisa que o canal não é monetizado e esconde o RPM', async () => {
    stubRevenue({ summary: { ...SUMMARY, monetized: false } });
    renderPage();
    expect(await screen.findByText(/Canal ainda não monetizado/)).toBeInTheDocument();
    // O valor do cartão some; o cabeçalho "RPM" da tabela por vídeo continua.
    expect(screen.queryByText(/US\$\s25,55/)).not.toBeInTheDocument();
  });

  it('mostra o estado vazio quando não há receita no período', async () => {
    stubRevenue({
      summary: { ...SUMMARY, revenue_usd: '0.00', rpm: null, margin_usd: '0.00' },
      series: { group: 'source', keys: [], days: [] },
      byVideo: { items: [] },
    });
    renderPage();
    expect(await screen.findByText('Sem dados de receita ainda')).toBeInTheDocument();
  });

  it('rotula a parte estimada do YouTube e mantém o aviso de revisão', async () => {
    stubRevenue();
    renderPage();
    expect(await screen.findByText(/parte estimada pelo YouTube: 2,2%/)).toBeInTheDocument();
    expect(
      screen.getByText(/o YouTube pode revisar a receita por alguns dias/),
    ).toBeInTheDocument();
  });

  it('margem negativa mostra o sinal de menos, a palavra prejuízo e a cor de perda', async () => {
    stubRevenue({
      summary: { ...SUMMARY, margin_usd: '-2.00', margin_pct: '-200.0' },
      monthly: {
        months: [{ month: '2026-11', revenue_usd: '1.00', cost_usd: '3.00', margin_usd: '-2.00' }],
      },
    });
    renderPage();
    const cell = await screen.findByRole('cell', { name: /−US\$\s2,00/ });
    expect(cell).toHaveClass('text-danger-fg');
    expect(cell).toHaveTextContent('prejuízo');
  });

  it('abre o lançamento manual pelo botão do cabeçalho', async () => {
    stubRevenue();
    renderPage();
    await screen.findByText(/parte estimada pelo YouTube/);
    await userEvent.click(screen.getByRole('button', { name: 'Novo lançamento' }));
    expect(await screen.findByRole('button', { name: 'Salvar lançamento' })).toBeInTheDocument();
  });

  it('não tem violações de acessibilidade com dados', async () => {
    stubRevenue();
    const { container } = renderPage();
    await screen.findByText(/parte estimada pelo YouTube/);
    expect(await axe(container)).toHaveNoViolations();
  });
});

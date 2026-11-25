import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { axe } from 'jest-axe';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { ToastProvider } from '@/components/Toaster';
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

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

interface Data {
  summary?: unknown;
  series?: unknown;
  monthly?: unknown;
  byVideo?: unknown;
  projects?: unknown;
  /** Valores resolvidos do namespace `revenue`. */
  settings?: Record<string, unknown>;
  /** Rotas (`summary`, `series`, `monthly`, `by-video`) que respondem 500. */
  failing?: string[];
  /** Rotas que nunca respondem (estado de carregamento). */
  hanging?: string[];
}

const urls: string[] = [];

/** fetch falso com as respostas do painel; o SSE não é usado nestes testes. */
function stubRevenue(data: Data = {}) {
  urls.length = 0;
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(urlOf(input), 'http://localhost');
      const path = url.pathname;
      const method = (
        input instanceof Request ? input.method : (init?.method ?? 'GET')
      ).toUpperCase();
      urls.push(`${method} ${path}${url.search}`);
      const last = path.split('/').pop() ?? '';
      if (data.hanging?.includes(last)) return new Promise<Response>(() => undefined);
      if (data.failing?.includes(last)) {
        return json({ title: 'falhou', code: 'internal.error' }, 500);
      }
      if (path === '/api/v1/projects') {
        return json(data.projects ?? { items: [PROJECT], next_cursor: null });
      }
      if (path.endsWith('/settings/revenue')) {
        return json({
          namespace: 'revenue',
          values: data.settings ?? { display_currency: 'USD', default_fx_rate: null },
          origins: {},
        });
      }
      if (path.endsWith('/revenue/summary')) return json(data.summary ?? SUMMARY);
      if (path.endsWith('/revenue/series')) return json(data.series ?? SERIES);
      if (path.endsWith('/revenue/monthly')) return json(data.monthly ?? MONTHLY);
      if (path.endsWith('/revenue/by-video')) return json(data.byVideo ?? BY_VIDEO);
      if (path.endsWith('/revenue/entries') && method === 'POST') return json({ id: 'e1' }, 201);
      if (path.endsWith('/monetization/links')) return json([]);
      return json({ items: [], next_cursor: null });
    }),
  );
}

function renderPage(entry = '/p/canal/revenue') {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const tree = (
    <QueryClientProvider client={client}>
      <ToastProvider>
        <MemoryRouter initialEntries={[entry]}>
          <Routes>
            <Route path="/p/:slug/revenue" element={<RevenuePage />} />
          </Routes>
        </MemoryRouter>
      </ToastProvider>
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

  it('mostra esqueleto enquanto carrega, sem o texto de "sem dados"', async () => {
    stubRevenue({ hanging: ['summary'] });
    renderPage();
    expect(
      await screen.findByRole('status', { name: 'Carregando a receita…' }),
    ).toBeInTheDocument();
    expect(screen.queryByText('Sem dados de receita ainda')).not.toBeInTheDocument();
  });

  it('projeto inexistente mostra "Projeto não encontrado" em vez de página vazia', async () => {
    stubRevenue({ projects: { items: [], next_cursor: null } });
    renderPage();
    expect(await screen.findByRole('alert')).toHaveTextContent('Projeto não encontrado.');
  });

  it('falha em uma consulta mostra erro só naquela seção, com retry, e mantém o resto', async () => {
    stubRevenue({ failing: ['series'] });
    renderPage();
    expect(
      await screen.findByText('Não foi possível carregar o gráfico de receita por dia.'),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Nenhuma receita no período/)).not.toBeInTheDocument();
    // as outras seções continuam
    expect(screen.getByRole('cell', { name: /Canal \(sem vídeo\)/ })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
  });

  it('falha em por-vídeo e mensal não vira "Nenhuma receita"', async () => {
    stubRevenue({ failing: ['by-video', 'monthly'] });
    renderPage();
    expect(await screen.findByText('Não foi possível carregar a receita por vídeo.')).toBeVisible();
    expect(
      screen.getByText('Não foi possível carregar a receita e o custo por mês.'),
    ).toBeVisible();
    expect(screen.queryByText('Nenhuma receita por vídeo no período.')).not.toBeInTheDocument();
  });

  it('falha no resumo mostra o erro da página', async () => {
    stubRevenue({ failing: ['summary'] });
    renderPage();
    expect(await screen.findByText('Não foi possível carregar a receita.')).toBeInTheDocument();
  });

  it('o período vem da URL e a troca atualiza a seleção e as consultas', async () => {
    stubRevenue();
    renderPage('/p/canal/revenue?periodo=year');
    await screen.findByText(/parte estimada pelo YouTube/);
    expect(screen.getByRole('button', { name: '12 meses' })).toHaveAttribute(
      'aria-pressed',
      'true',
    );
    await userEvent.click(screen.getByRole('button', { name: '90 dias' }));
    expect(screen.getByRole('button', { name: '90 dias' })).toHaveAttribute('aria-pressed', 'true');
    await waitFor(() => {
      const summaryCalls = urls.filter((u) => u.includes('/revenue/summary'));
      expect(summaryCalls.length).toBeGreaterThanOrEqual(2);
      expect(new Set(summaryCalls).size).toBe(summaryCalls.length);
    });
  });

  it('RPM nulo explica "sem dados"; zero real continua US$ 0,00', async () => {
    stubRevenue({
      summary: { ...SUMMARY, rpm: null, cost_usd: '0.00', revenue_per_video_usd: null },
      byVideo: {
        items: [
          { publication_id: 'a', label: 'Vídeo zero', revenue_usd: '0.00', views: 0, rpm: null },
        ],
      },
    });
    renderPage();
    expect(await screen.findByText('sem visualizações no período')).toBeInTheDocument();
    expect(screen.getByText('nenhum vídeo publicado no período')).toBeInTheDocument();
    expect(screen.getAllByText(/US\$\s0,00/).length).toBeGreaterThan(0);
    // views = 0 aparece como 0, não como travessão
    expect(screen.getByRole('cell', { name: '0' })).toBeInTheDocument();
  });

  it('marca RPM, CPM e margem com o selo "estimativa"', async () => {
    stubRevenue();
    renderPage();
    await screen.findByText(/parte estimada pelo YouTube/);
    const badges = screen.getAllByRole('note', { name: /Valor estimado/ });
    expect(badges).toHaveLength(3);
    expect(badges[0]).toHaveTextContent('estimativa');
  });

  it('não monetizado oferece Importar CSV e Novo lançamento', async () => {
    stubRevenue({ summary: { ...SUMMARY, monetized: false } });
    renderPage();
    const status = (await screen.findByText(/Canal ainda não monetizado/)).closest(
      'p',
    ) as HTMLElement;
    expect(status).toHaveTextContent(/Canal ainda não monetizado/);
    expect(within(status).getByRole('button', { name: 'Importar CSV' })).toBeInTheDocument();
    await userEvent.click(within(status).getByRole('button', { name: 'Novo lançamento' }));
    expect(await screen.findByRole('button', { name: 'Salvar lançamento' })).toBeInTheDocument();
  });

  it('ao salvar um lançamento, mostra o toast e refaz as consultas (inclusive a Visão Geral)', async () => {
    stubRevenue();
    renderPage();
    await screen.findByText(/parte estimada pelo YouTube/);
    const before = urls.filter((u) => u.includes('/revenue/summary')).length;
    await userEvent.click(screen.getByRole('button', { name: 'Novo lançamento' }));
    await userEvent.selectOptions(await screen.findByLabelText('Moeda'), 'USD');
    await userEvent.type(screen.getByLabelText('Valor'), '10');
    await userEvent.click(screen.getByRole('button', { name: 'Salvar lançamento' }));
    expect(await screen.findByText('Lançamento salvo.')).toBeInTheDocument();
    await waitFor(() => {
      expect(urls.filter((u) => u.includes('/revenue/summary')).length).toBeGreaterThan(before);
    });
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'Salvar lançamento' })).not.toBeInTheDocument();
    });
  });

  it('não tem violações de acessibilidade com o diálogo aberto', async () => {
    stubRevenue();
    const { container } = renderPage();
    await screen.findByText(/parte estimada pelo YouTube/);
    await userEvent.click(screen.getByRole('button', { name: 'Novo lançamento' }));
    await screen.findByRole('button', { name: 'Salvar lançamento' });
    expect(await axe(container)).toHaveNoViolations();
  });

  it('BRL com taxa converte os valores e mostra a taxa usada', async () => {
    stubRevenue({ settings: { display_currency: 'BRL', default_fx_rate: '5.2000' } });
    renderPage();
    expect(await screen.findByText(/convertidos a R\$\s5,2000 por US\$ 1/)).toBeInTheDocument();
    // 51,10 USD x 5,2 = 265,72 BRL
    expect((await screen.findAllByText(/R\$\s265,72/)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/US\$\s51,10/)).not.toBeInTheDocument();
    expect(screen.queryByText(/não há taxa de câmbio/)).not.toBeInTheDocument();
  });

  it('BRL sem taxa mostra USD com o aviso', async () => {
    stubRevenue({ settings: { display_currency: 'BRL', default_fx_rate: null } });
    renderPage();
    expect(await screen.findByText(/não há taxa de câmbio/)).toBeInTheDocument();
    expect((await screen.findAllByText(/US\$\s51,10/)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/convertidos a/)).not.toBeInTheDocument();
  });

  it('USD não muda e não mostra avisos de taxa', async () => {
    stubRevenue();
    renderPage();
    expect((await screen.findAllByText(/US\$\s51,10/)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/convertidos a/)).not.toBeInTheDocument();
    expect(screen.queryByText(/não há taxa de câmbio/)).not.toBeInTheDocument();
  });
});

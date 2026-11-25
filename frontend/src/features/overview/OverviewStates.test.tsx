import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { MemoryRouter, Route, Routes } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { AlertsPanel, describeAlert } from './AlertsPanel';
import OverviewPage from './OverviewPage';

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json' },
  });
}

const OVERVIEW = {
  projects: [],
  quota: { youtube_used: 0, youtube_limit: 10000, next_reset_at: '2026-11-25T08:00:00Z' },
  disk: { total_bytes: 0, quota_bytes: 1024, percent: 12, state: 'ok' },
  alerts: [],
  revenue_month: { revenue_usd: '0.00', cost_usd: '0.00', margin_usd: '0.00', margin_pct: null },
};

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={['/']}>
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/projects/new" element={<p>Tela de novo projeto</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('OverviewPage: carga, erro e vazio', () => {
  it('não mostra "US$ 0,00" nem "Nenhum alerta" enquanto carrega', () => {
    vi.stubGlobal('fetch', () => new Promise<Response>(() => undefined));
    renderPage();
    expect(screen.queryByText(/Nenhum alerta/)).not.toBeInTheDocument();
    expect(screen.queryByText('US$ 0,00')).not.toBeInTheDocument();
    expect(screen.getAllByRole('status').length).toBeGreaterThan(0);
  });

  it('mostra erro com "Tentar de novo" e não afirma que não há alertas', async () => {
    vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://localhost').pathname;
      return Promise.resolve(
        path === '/api/v1/overview' ? json({ title: 'Falhou' }, 500) : json({ items: [] }),
      );
    });
    renderPage();
    expect(await screen.findByText('Não foi possível carregar a visão geral.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Tentar de novo' })).toBeInTheDocument();
    expect(screen.queryByText(/Nenhum alerta/)).not.toBeInTheDocument();
  });

  it('sem projetos, oferece "+ Novo projeto" e só diz "sem alertas" após o sucesso', async () => {
    vi.stubGlobal('fetch', (input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://localhost').pathname;
      return Promise.resolve(
        path === '/api/v1/overview' ? json(OVERVIEW) : json({ items: [], next_cursor: null }),
      );
    });
    renderPage();
    expect(await screen.findByText(/Nenhum alerta/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: '+ Novo projeto' })).toBeInTheDocument();
    expect(screen.getByText('12,0%')).toBeInTheDocument();
  });
});

describe('AlertsPanel', () => {
  it('omite a porcentagem quando ela vem nula, em vez de "0%"', () => {
    const view = describeAlert({ kind: 'disk_alert', pct: null } as never);
    expect(view.text).not.toMatch(/0%/);
    expect(describeAlert({ kind: 'disk_alert', pct: 85 } as never).text).toMatch(/85%/);
  });

  it('colore o ícone de severidade com tokens', () => {
    const { container } = render(
      <MemoryRouter>
        <AlertsPanel alerts={[{ kind: 'quota_exhausted', pct: null } as never]} />
      </MemoryRouter>,
    );
    expect(container.querySelector('.text-danger-fg')).not.toBeNull();
  });
});

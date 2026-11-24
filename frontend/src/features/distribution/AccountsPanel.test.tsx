import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, within } from '@testing-library/react';
import { axe } from 'jest-axe';
import { MemoryRouter } from 'react-router-dom';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { urlOf } from '@/lib/text';

import { AccountsPanel } from './AccountsPanel';

function json(body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { 'content-type': 'application/json' },
  });
}

const PLATFORMS = {
  accounts: [
    {
      id: 'acc-tt',
      platform: 'tiktok',
      label: '@canal',
      status: 'connected',
      capabilities: {},
      quota: { used: 3, limit: 15, resets_at: '2026-12-02T03:00:00Z' },
    },
    {
      id: 'acc-yt',
      platform: 'youtube',
      label: 'Canal YT',
      status: 'revoked',
      capabilities: {},
      quota: null,
    },
  ],
  unavailable: [{ platform: 'x', reason: 'o adaptador de x não está ativo' }],
};

function stub() {
  vi.stubGlobal(
    'fetch',
    vi.fn((input: RequestInfo | URL) => {
      const path = new URL(urlOf(input), 'http://localhost').pathname;
      if (path === '/api/v1/projects/p1/platforms') return Promise.resolve(json(PLATFORMS));
      return Promise.resolve(json({ code: 'not_found' }));
    }),
  );
}

function renderPanel() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <AccountsPanel projectId="p1" slug="canal" timeZone="America/Sao_Paulo" />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('AccountsPanel', () => {
  it('mostra a cota com aria-valuenow e o horário em que reinicia', async () => {
    stub();
    renderPanel();

    const bar = await screen.findByRole('progressbar', { name: 'Cota de TikTok' });
    expect(bar).toHaveAttribute('aria-valuenow', '3');
    expect(bar).toHaveAttribute('aria-valuemax', '15');
    expect(screen.getByText(/Reinicia às/)).toBeInTheDocument();
  });

  it('avisa que posts do TikTok ficam privados até a auditoria e oferece reconectar quando revogada', async () => {
    stub();
    renderPanel();

    expect(
      await screen.findByText('Seus posts ficam privados até a auditoria do TikTok.'),
    ).toBeInTheDocument();
    const reconnect = screen.getByRole('link', { name: 'Abrir Configurações para reconectar' });
    expect(reconnect).toHaveAttribute('href', '/p/canal/settings/accounts');
  });

  it('marca o X como indisponível, nunca como pronto', async () => {
    stub();
    renderPanel();

    const card = (await screen.findByRole('heading', { name: 'X' })).closest('article');
    expect(card).not.toBeNull();
    expect(within(card as HTMLElement).getByText('Indisponível')).toBeInTheDocument();
  });

  it('não tem violações de acessibilidade', async () => {
    stub();
    const { container } = renderPanel();
    await screen.findByRole('progressbar', { name: 'Cota de TikTok' });

    expect(await axe(container)).toHaveNoViolations();
  });
});
